"""저장소의 원본 파일과 데이터 폴더(작업 사본)의 같은 이름 파일을 견줘 동일 / 유사 / 불일치로 나눈다. 아무것도 지우거나 옮기지 않고 표만 만든다.

사용(저장소 루트에서): python -I -X utf8 scripts/check_duplicate_files.py --data-root <데이터 폴더> [--out docs/pipeline/duplicate_files.md]
견주는 쌍(원본 경로 = 저장소 기준, 중복 경로 = 데이터 폴더 기준)
  - 데이터 폴더 notebooks/*.ipynb  ↔ 저장소 notebooks/ 같은 이름 (소스만 비교: 출력·실행 번호 제외)
  - 데이터 폴더 src/parsing/*.py   ↔ 저장소 src/parsers/ 같은 이름, src/chunking, src/compare, src/review 도 같은 방식
  - 데이터 폴더 chunks/ 의 검증 문서 ↔ 저장소 docs/chunking/ 같은 이름
  - 데이터 폴더 RFP_파싱_검증_보고서.md ↔ 저장소 docs/data/ 같은 이름
판정: 동일 = 줄바꿈 문자만 다르고 내용이 같음(SHA-256 같음) / 유사 = 같지 않지만 글자 유사도 0.9 이상(노트북은 소스 기준) / 불일치 = 그 미만.
조치(제안): 동일 → 원본 유지, 복사본은 링크로 대체 가능 / 유사·불일치 → 변경 이력 확인(어느 쪽이 최신인지 사람이 정함).
조치는 코디네이터가 정한다. 이 코드는 표만 만든다.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--data-root", required=True)
ap.add_argument("--out", default=str(REPO / "docs/pipeline/duplicate_files.md"))
ap.add_argument("--json")
a = ap.parse_args()
data = Path(a.data_root)


def text_of(p: Path) -> str:
    if p.suffix == ".ipynb":
        nb = json.loads(p.read_text(encoding="utf-8"))
        return "\n".join(f"[{c['cell_type']}]\n" + "".join(c.get("source", [])) for c in nb["cells"])
    return p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")


def judge(a_: Path, b_: Path) -> tuple[str, float]:
    ta, tb = text_of(a_), text_of(b_)
    sha = lambda t: hashlib.sha256(t.encode("utf-8")).hexdigest()
    if sha(ta) == sha(tb):
        return "동일", 1.0
    ratio = difflib.SequenceMatcher(None, ta[:60000], tb[:60000], autojunk=False).quick_ratio() if len(ta) + len(tb) > 120000 else difflib.SequenceMatcher(None, ta, tb, autojunk=False).ratio()
    return ("유사" if ratio >= 0.9 else "불일치"), round(ratio, 3)


pairs = []
for src_dir, dst_dir, pat in (("notebooks", "notebooks", "*.ipynb"), ("src/parsing", "src/parsers", "*.py"), ("src/chunking", "src/chunking", "*.py"),
                              ("src/compare", "src/compare", "*.py"), ("src/review", "src/review", "*.py"), ("chunks", "docs/chunking", "*"), (".", "docs/data", "RFP_*.md")):
    for d in sorted((data / src_dir).glob(pat)):
        if d.is_file() and (REPO / dst_dir / d.name).exists():
            pairs.append(((REPO / dst_dir / d.name), d))
# 같은 내용인데 이름이 다른 노트북(개명 전·후)은 소스가 같은 것끼리 짝짓는다
repo_nb = list((REPO / "notebooks").glob("*.ipynb"))
for d in sorted((data / "notebooks").glob("*.ipynb")):
    if (REPO / "notebooks" / d.name).exists():
        continue
    best = max(repo_nb, key=lambda r: difflib.SequenceMatcher(None, text_of(r)[:20000], text_of(d)[:20000], autojunk=False).quick_ratio(), default=None)
    if best is not None and judge(best, d)[1] >= 0.6:
        pairs.append((best, d))
rows = []
for orig, dup in pairs:
    st, r = judge(orig, dup)
    act = "원본 유지, 복사본은 링크로 대체 가능" if st == "동일" else "변경 이력 확인(어느 쪽이 최신인지 확인)"
    rows.append({"original": orig.relative_to(REPO).as_posix(), "duplicate": "<데이터 폴더>/" + dup.relative_to(data).as_posix(), "match": st, "similarity": r, "action": act})
cnt = {k: sum(1 for r in rows if r["match"] == k) for k in ("동일", "유사", "불일치")}
md = ["# 겹치는 파일 비교 (동일 / 유사 / 불일치)", "", f"쌍 {len(rows)}개: {cnt}. 코드는 아무것도 지우거나 옮기지 않았고, 조치는 제안입니다(결정은 코디네이터).", "",
      "| 원본 경로 | 중복 경로 | 내용 일치 | 유사도 | 조치 |", "|---|---|---|---|---|"]
md += [f"| `{r['original']}` | `{r['duplicate']}` | {r['match']} | {r['similarity']} | {r['action']} |" for r in rows]
Path(a.out).write_text("\n".join(md) + "\n", encoding="utf-8")
if a.json:
    Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"쌍 {len(rows)}개:", cnt, "->", Path(a.out).name)
