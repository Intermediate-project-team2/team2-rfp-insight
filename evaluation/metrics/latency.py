from collections.abc import Sequence

import numpy as np


def summarize_latency(latencies_ms: Sequence[float]) -> dict[str, float]:
    """검색 시간의 평균과 P50, P95를 밀리초 단위로 반환한다."""
    values = np.asarray(latencies_ms, dtype=float)
    if values.ndim != 1 or values.size == 0:
        raise ValueError("검색 시간은 비어 있지 않은 일차원 목록이어야 합니다.")
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("검색 시간은 유한한 0 이상의 값이어야 합니다.")
    p50, p95 = np.percentile(values, [50, 95], method="linear")
    return {"mean_ms": float(values.mean()), "p50_ms": float(p50), "p95_ms": float(p95)}
