"""검색 요청과 선택적 세부 구간의 경과 시간을 측정하고 성공한 요청만 요약한다."""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import perf_counter
from typing import Literal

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


@dataclass
class RequestTiming:
    purpose: Literal["service", "document_candidates"]
    k: int
    elapsed_ms: float | None = None
    stages_ms: dict[str, float] = field(default_factory=dict)
    failed: bool = False

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        """분리 가능한 필터 준비, 임베딩, 검색, 포맷팅 등의 구간을 누적한다."""
        start = perf_counter()
        try:
            yield
        finally:
            elapsed = (perf_counter() - start) * 1000
            self.stages_ms[name] = self.stages_ms.get(name, 0.0) + elapsed


@contextmanager
def measure_retrieval(
    purpose: Literal["service", "document_candidates"], k: int
) -> Iterator[RequestTiming]:
    """질문·필터 입력부터 출처 포함 컨텍스트 완성까지만 감싼다.

    색인은 진입 전, 정답 매칭·저장·생성은 종료 후 실행한다.
    예외는 호출자에게 전파하며 요청 기록은 블록 밖에서도 사용할 수 있다.
    """
    if purpose not in ("service", "document_candidates"):
        raise ValueError("알 수 없는 검색 목적입니다.")
    if type(k) is not int or k < 1:
        raise ValueError("k는 양의 정수여야 합니다.")
    timing = RequestTiming(purpose, k)
    start = perf_counter()
    try:
        yield timing
    except Exception:
        timing.failed = True
        raise
    finally:
        timing.elapsed_ms = (perf_counter() - start) * 1000


def summarize_timings(timings: Sequence[RequestTiming]) -> list[dict]:
    """서비스 K와 문서 후보 조회 수별로 성공·오류 건수와 지연 시간을 구분한다."""
    groups = defaultdict(list)
    for timing in timings:
        if timing.elapsed_ms is None:
            raise ValueError("종료되지 않은 요청입니다.")
        groups[timing.purpose, timing.k].append(timing)

    summaries = []
    for (purpose, k), requests in groups.items():
        samples = [r.elapsed_ms for r in requests if not r.failed]
        summaries.append({
            "purpose": purpose,
            "k": k,
            "success_count": len(samples),
            "error_count": len(requests) - len(samples),
            "latency": summarize_latency(samples) if samples else None,
        })
    return summaries
