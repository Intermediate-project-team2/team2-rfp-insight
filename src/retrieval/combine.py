"""여러 검색이 찾은 청크를 합쳐 LLM에 줄 청크를 고른다.

찾은 순서대로 적은 chunk_id 목록을 받아, 같은 모양의 목록을 돌려준다. 그래서 고르는 방법만 다른 것으로 바꿔 끼울 수 있다.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping

# RRF에서 흔히 쓰는 기본값이다. 63번 실험도 이 값으로 쟀다
RRF_CONSTANT = 60


def to_parents(child_ids: Iterable[str], parent_of: Mapping[str, str]) -> list[str]:
    """작은 조각(child)을 그 조각이 들어 있던 큰 청크(parent)로 바꾼다. 같은 parent는 먼저 나온 자리에 하나만 남긴다."""
    return list(dict.fromkeys(parent_of[child_id] for child_id in child_ids))


def append_new(base: list[str], extra: list[str], n_base: int, n_extra: int) -> list[str]:
    """base의 앞 n_base개는 그대로 두고, extra에서 겹치지 않는 것을 앞에서부터 최대 n_extra개 붙인다.

    base를 건드리지 않으므로 지금 찾던 청크를 잃지 않는다. 어느 쪽이 모자라도 다른 쪽을 더 넣어 채우지 않는다.
    """
    if n_base < 0 or n_extra < 0:   # 음수로 자르면 오류 없이 "뒤의 몇 개를 뺀 전부"가 된다
        raise ValueError(f"n_base({n_base})와 n_extra({n_extra})는 0 이상이어야 합니다.")
    kept = base[:n_base]
    new = [chunk_id for chunk_id in dict.fromkeys(extra) if chunk_id not in kept]
    return kept + new[:n_extra]


def mix_ranks(rankings: Iterable[list[str]], constant: int = RRF_CONSTANT) -> list[str]:
    """여러 검색의 순위를 더해 하나의 순서로 섞는다(RRF, Reciprocal Rank Fusion).

    청크마다 1 / (constant + 순위)를 더하므로, 여러 검색에서 함께 앞에 나온 청크가 앞으로 온다. 점수의 단위가 다른 검색도 섞을 수 있다.
    constant가 클수록 1위와 그다음 순위의 차이가 작아진다. 합이 같으면 먼저 적은 검색의 청크가 앞에 온다.
    한 목록에 같은 번호가 두 번 있으면 두 번 더해지므로, parent로 바꾼 목록은 to_parents로 만든 것을 넣는다.
    """
    total: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            total[chunk_id] += 1 / (constant + rank)
    return sorted(total, key=lambda chunk_id: -total[chunk_id])
