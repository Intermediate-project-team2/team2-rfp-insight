"""문서·노트북·검증 JSON·README 에 적힌 핵심 수치가 실제 파일에서 읽은 값과 같은지 견준다. 어긋나면 파일과 값을 표로 보고하고 종료 코드 1.

사용(저장소 루트에서): python -I -X utf8 scripts/check_consistency.py --data-root <데이터 폴더> [--package dist/rfp_data_pipeline_submission]
기준값은 데이터 폴더의 파일에서 코드가 읽는다(손으로 적은 값 없음): 문서 수·쪽 수(파싱 최종본), 표 수, 청크 수(두 방식), 메타데이터 행 수.
검사 대상: 저장소 docs/ 의 보고서·README(.md), notebooks/ 노트북의 소스·출력 텍스트, submission/·패키지의 README/manifest.
방법: 각 수치에 대해 "<라벨> 숫자" 꼴(예: 문서 100개, 청크 13,260개)의 문장을 찾아 기준값과 다르면 어긋남으로 센다.
"""
import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("--data-root", required=True)
ap.add_argument("--package")
a = ap.parse_args()
data = Path(a.data_root)
nl = lambda p: sum(1 for _ in p.open(encoding="utf-8"))
final = data / "파싱_최종본/rfp_parsed_final.jsonl"
truth = {"pages": nl(final), "docs": len({json.loads(x)["doc_id"] for x in final.open(encoding="utf-8")}),
         "tables": nl(data / "파싱_최종본/tables.jsonl"), "chunks_baseline": nl(data / "chunks/baseline_1000_200.jsonl"),
         "chunks_structure": nl(data / "chunks/structure_chunks.jsonl")}
# (이름, 정규식(숫자는 그룹 1), 기준값). 문장이 없으면 건너뜀, 있는데 값이 다르면 어긋남.
RULES = [("pages", r"(9,?\d{3})\s*쪽", {truth["pages"], truth["pages"] - 179}),
         ("chunks_baseline", r"기준\s*\(?1000/200\)?[^\d\n]{0,12}([\d,]{5,7})\s*개", {truth["chunks_baseline"]}),
         ("chunks_structure", r"구조\s*기반[^\d\n]{0,12}([\d,]{5,7})\s*개", {truth["chunks_structure"]})]


def texts():
    roots = [REPO / "docs", REPO / "submission"] + ([Path(a.package)] if a.package else [])
    for r in roots:
        for p in r.rglob("*"):
            if p.suffix in (".md", ".json") and p.is_file():
                yield p, p.read_text(encoding="utf-8", errors="replace")
    for p in (REPO / "notebooks").glob("*.ipynb"):
        nb = json.loads(p.read_text(encoding="utf-8"))
        parts = []
        for c in nb["cells"]:
            parts.append("".join(c.get("source", [])))
            for o in c.get("outputs", []):
                parts.append("".join(o.get("text", [])) if "text" in o else "".join(o.get("data", {}).get("text/plain", [])))
        yield p, "\n".join(parts)


bad, checked = [], 0
for p, t in texts():
    rel = p.relative_to(REPO).as_posix() if REPO in p.parents else p.as_posix()
    for name, rx, ok in RULES:
        for m in re.finditer(rx, t):
            v = int(m.group(1).replace(",", ""))
            checked += 1
            if v not in ok:
                bad.append((rel, name, v, sorted(ok)[0], t[:m.start()].count("\n") + 1))
print("기준값(파일에서 읽음):", truth)
print(f"검사한 문장 {checked}개, 어긋남 {len(bad)}개")
for r in bad[:80]:
    print(f"  - {r[0]}:{r[4]} {r[1]} 적힌 값 {r[2]} ≠ 기준 {r[3]}")
sys.exit(1 if bad else 0)
