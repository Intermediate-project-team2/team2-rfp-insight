"""눈 확인 표본 뽑기: 문서 크기(쪽수)·형식(HWP 변환/원래 PDF)별 층화 + 규칙이 후보를 못 찾은 문서 전부."""
import random

SIZE = lambda n: "소(≤40쪽)" if n <= 40 else "중(41~100쪽)" if n <= 100 else "대(101쪽~)"


def pick(rows: list[dict], fmt: dict, n_per: int = 7, seed: int = 15) -> tuple[list[str], dict]:
    """rows: build_table 결과, fmt: doc_id -> '.hwp'/'.pdf'. 반환: (표본 doc_id, 층별 문서 수)."""
    rng = random.Random(seed)
    strata: dict = {}
    for r in rows:
        strata.setdefault((fmt[r["doc_id"]], SIZE(r["전체쪽수"])), []).append(r["doc_id"])
    chosen = []
    for key in sorted(strata):
        ids = sorted(strata[key])
        chosen += ids if len(ids) <= 4 else rng.sample(ids, min(n_per, len(ids)))
    empty = [r["doc_id"] for r in rows
             if any(r[f"{i}_대표쪽"] is None for i in ("요구조건", "대상기관", "예산", "제출방식"))]
    return sorted(set(chosen) | set(empty)), {f"{k[0]} {k[1]}": len(v) for k, v in strata.items()}
