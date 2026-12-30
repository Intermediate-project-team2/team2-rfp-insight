"""여러 검색이 찾은 청크를 합쳐 LLM에 줄 청크를 고른다.

찾은 순서대로 적은 chunk_id 목록을 받아, 같은 모양의 목록을 돌려준다. 그래서 고르는 방법만 다른 것으로 바꿔 끼울 수 있다.
"""

from collections.abc import Iterable, Mapping


def to_parents(child_ids: Iterable[str], parent_of: Mapping[str, str]) -> list[str]:
    """작은 조각(child)을 그 조각이 들어 있던 큰 청크(parent)로 바꾼다. 같은 parent는 먼저 나온 자리에 하나만 남긴다."""
    return list(dict.fromkeys(parent_of[child_id] for child_id in child_ids))


def append_new(base: list[str], extra: list[str], n_base: int, n_extra: int) -> list[str]:
    """base의 앞 n_base개는 그대로 두고, extra에서 겹치지 않는 것을 앞에서부터 최대 n_extra개 붙인다.

    base를 건드리지 않으므로 지금 찾던 청크를 잃지 않는다. 어느 쪽이 모자라도 다른 쪽을 더 넣어 채우지 않는다.
    """
    kept = base[:n_base]
    return kept + [chunk_id for chunk_id in extra if chunk_id not in kept][:n_extra]
