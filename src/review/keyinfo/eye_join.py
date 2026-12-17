"""눈 확인 기록(eye_log.csv)을 결과표에 붙인다. 판정은 사람이 PDF 쪽 이미지를 보고 적은 것이다."""
import csv
from pathlib import Path

INFOS = ["요구조건", "대상기관", "예산", "제출방식"]


def load_log(path: Path) -> dict:
    """{(doc_id, 정보): {쪽: 판정}}"""
    out: dict = {}
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            out.setdefault((r["doc_id"], r["정보"]), {})[int(r["쪽"])] = r["판정"]
    return out


def attach(rows: list[dict], log: dict) -> list[dict]:
    """각 정보마다 '눈확인' 한 칸을 더한다: 맞음/아님/일부(대표쪽을 본 결과), 다른쪽만, 안 봄, 후보없음."""
    for r in rows:
        for info in INFOS:
            rep = r[f"{info}_대표쪽"]
            seen = log.get((r["doc_id"], info), {})
            r[f"{info}_본쪽"] = " ".join(f"{p}{v}" for p, v in sorted(seen.items()))
            if rep is None:
                r[f"{info}_눈확인"] = "후보없음" if not seen else "후보없음(다른 쪽 확인)"
            elif rep in seen:
                r[f"{info}_눈확인"] = seen[rep]
            elif seen:
                r[f"{info}_눈확인"] = "대표쪽 안 봄(다른 쪽 확인)"
            else:
                r[f"{info}_눈확인"] = "안 봄"
        r["눈확인_문서"] = any(r[f"{i}_눈확인"] not in ("안 봄",) and r[f"{i}_본쪽"] for i in INFOS)
    return rows
