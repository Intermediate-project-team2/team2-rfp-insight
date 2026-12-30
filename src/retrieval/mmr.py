"""질문 관련도와 이미 선택한 후보와의 코사인 유사도로 MMR 순위를 계산한다."""

from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike


def mmr_select(scores: Sequence[float], vectors: ArrayLike, k: int, lambda_mult: float) -> list[int]:
    """선택 순서대로 입력 인덱스를 반환한다. 동점이면 입력 순위가 앞선 후보를 택한다."""
    if type(k) is not int or k < 1 or not 0 <= lambda_mult <= 1:
        raise ValueError("k는 양의 정수, lambda_mult는 0 이상 1 이하여야 합니다.")
    relevance = np.asarray(scores, dtype=float)
    x = np.asarray(vectors, dtype=float)
    n = len(scores)
    if n == 0 and x.size == 0:
        return []
    if relevance.shape != (n,) or x.ndim != 2 or len(x) != n:
        raise ValueError("후보마다 점수와 벡터가 하나씩 필요합니다.")
    norms = np.linalg.norm(x, axis=1)
    if not np.isfinite(relevance).all() or not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("MMR 점수와 벡터는 유한해야 하며 영벡터는 사용할 수 없습니다.")
    x = x / norms[:, None]
    available = np.ones(n, dtype=bool)
    redundancy = np.full(n, -np.inf)
    chosen = []
    for step in range(min(k, n)):
        values = lambda_mult * relevance - (1 - lambda_mult) * redundancy if step else relevance
        i = int(np.argmax(np.where(available, values, -np.inf)))
        available[i] = False
        chosen.append(i)
        # 전체 유사도 행렬을 저장하지 않고 새로 선택된 후보와의 유사도만 계산한다.
        redundancy = np.maximum(redundancy, np.einsum("ij,j->i", x, x[i]))
    return chosen
