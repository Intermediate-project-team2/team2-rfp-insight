"""HWP 원본의 표 구조로 쪽 경계 표의 이어짐을 따로 확인한다 (청킹 규칙과 별개의 근거).

방법: 앞 쪽 표의 끝 행 2개와 다음 쪽 표의 첫 행 3개를 HWP 원본 표(parsed/hwp_reference.jsonl)의 행과 글로 맞춘다.
  - 앞 끝 행과 다음 첫 행이 같은 HWP 표의 이어진 행(0~3행 차이)에 대응하면 '이어짐'
  - 두 쪽의 대응이 서로 다른 HWP 표에만 있으면 '새 표'
  - 대응이 없거나(대응 실패), 같은 글이 여러 표에 있어 정해지지 않으면(모호) 판정하지 않는다
  - 같은 표인데 행이 3행보다 멀면 '추가 검토'
HWP 원본이 없는 문서는 'HWP 없음'이다. 이 결과는 청킹 규칙(chunk_structure)에 쓰지 않고, 규칙의 결과와 별도로 비교하는 데만 쓴다.
사용: review_table_boundaries.py 가 부른다. 단독 실행: python -I -X utf8 src/chunking/match_hwp_tables.py <프로젝트 루트> (parsed/hwp_reference.jsonl 이 있어야 함)
"""
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

REF = "parsed/hwp_reference.jsonl"


def norm(s: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", unicodedata.normalize("NFC", s.replace("<br>", "")))


def hwp_rows(table_list: list) -> list:
    """[(표 번호, 행, [칸 글(정규화)])]"""
    out = []
    for t in table_list:
        rows = defaultdict(list)
        for r, _, _, _, txt in t["cells"]:
            if norm(txt):
                rows[r].append(norm(txt))
        out += [(t["id"], r, rows[r]) for r in sorted(rows)]
    return out


def cells_of(line: str) -> list:
    return [x for x in (norm(c) for c in line.strip().strip("|").split("|")) if x]


def find_rows(line: str, hrows: list, need: float = 0.8) -> list:
    cells = [c for c in set(cells_of(line)) if len(c) >= 2]
    if not cells:
        return []
    hit = []
    for tid, r, hc in hrows:
        ok = sum(1 for c in cells if any(c == h or (len(c) >= 4 and (c in h or h in c) and min(len(c), len(h)) >= 0.7 * max(len(c), len(h))) for h in hc))
        if ok / len(cells) >= need and ok >= min(2, len(cells)):
            hit.append((tid, r))
    return hit


def decide(a: list, b: list) -> str:
    if not a or not b:
        return "대응 실패"
    near = {(x, y) for x in a for y in b if x[0] == y[0] and 0 <= y[1] - x[1] <= 3}
    if near:
        return "이어짐" if len({x[0] for x, _ in near}) == 1 else "모호"
    return "새 표" if not {x[0] for x in a} & {y[0] for y in b} else "추가 검토"


def judge(root: Path, rows: list) -> dict:
    """boundaries() 의 행마다 HWP 대응 판정을 돌려준다. {'문서|다음 쪽': 판정}. HWP 파일이 없으면 빈 값."""
    path = root / REF
    if not path.exists():
        return {}
    hwp = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        hwp[unicodedata.normalize("NFC", d["doc"]).strip()] = d["tables"]
    cache, out = {}, {}
    for r in rows:
        key = unicodedata.normalize("NFC", r["문서명"]).strip()
        if key not in hwp:
            out[f"{r['문서']}|{r['다음 쪽']}"] = "HWP 없음"
            continue
        hr = cache.setdefault(key, hwp_rows(hwp[key]))
        a = sorted({h for ln in r["앞 끝 행"] for h in find_rows(ln, hr)})
        b = sorted({h for ln in r["다음 첫 행"] for h in find_rows(ln, hr)})
        out[f"{r['문서']}|{r['다음 쪽']}"] = decide(a, b)
    return out


if __name__ == "__main__":
    import review_table_boundaries as RB
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    from collections import Counter
    print(dict(Counter(judge(root, RB.boundaries(root)).values())))
