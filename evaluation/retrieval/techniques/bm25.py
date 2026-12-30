"""BM25 키워드 검색. 질문과 같은 낱말이 든 청크를 찾는다.

벡터 검색은 뜻이 비슷한 글을 찾아서, 비슷한 글이 많으면 정작 필요한 청크가 뒤로 밀린다. BM25는 드문 낱말이 맞는 청크를 앞에 놓는다.
여기서는 찾기만 한다. 찾은 것을 벡터 검색 결과와 합치는 일은 combine.py가 한다.
"""

import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping

# 흔히 쓰는 기본값이다(rank_bm25 패키지의 기본값과 같다)
K1 = 1.5   # 같은 낱말이 여러 번 나올 때 점수를 얼마나 더 줄지
B = 0.75   # 긴 청크의 점수를 얼마나 깎을지


def split_letters(text: str) -> list[str]:
    """글을 비교할 조각으로 나눈다. 한글은 두 글자씩, 영문과 숫자는 통째로 쓴다.

    "보증금율은"과 "보증금율"은 그대로 비교하면 다른 낱말이지만, 두 글자씩 자르면 "보증", "증금", "금율"이 겹친다.
    """
    pieces = []
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", unicodedata.normalize("NFKC", text).lower()):
        whole = len(word) < 2 or word.isascii()
        pieces += [word] if whole else [word[i:i + 2] for i in range(len(word) - 1)]
    return pieces


class BM25:
    """청크의 낱말을 미리 세어 두고, 질문이 들어오면 점수가 높은 청크를 찾는다."""

    def __init__(self, texts: Mapping[str, str]):
        """texts는 {chunk_id: 글}이다. 글에는 기관명과 사업명이 있는 머리말도 넣는다. 벡터 색인도 머리말을 넣어 만들었다."""
        if not texts:
            raise ValueError("BM25로 찾을 청크가 없습니다.")
        self._found_in: dict[str, list[tuple[str, int]]] = defaultdict(list)   # 조각 → (그 조각이 있는 청크, 나온 횟수)
        self._length: dict[str, int] = {}
        for chunk_id, text in texts.items():
            counts = Counter(split_letters(text))
            self._length[chunk_id] = sum(counts.values())
            for piece, count in counts.items():
                self._found_in[piece].append((chunk_id, count))
        self._average = sum(self._length.values()) / len(self._length)

    def search(self, question: str, top_k: int, keep: Callable[[str], bool] | None = None) -> list[str]:
        """점수가 높은 순서로 chunk_id를 최대 top_k개 돌려준다. 질문과 겹치는 낱말이 없는 청크는 넣지 않는다.

        keep은 chunk_id를 받아 True나 False를 주는 함수다. True인 청크 안에서만 찾는다(예: 고른 공고의 청크만).
        낱말이 얼마나 드문지는 언제나 전체 청크로 센다.
        """
        if top_k < 1:
            raise ValueError(f"top_k({top_k})는 1 이상이어야 합니다.")
        score: dict[str, float] = defaultdict(float)
        for piece in sorted(set(split_letters(question))):   # 더하는 순서를 정해 두어 언제 실행해도 점수가 같다
            found = self._found_in.get(piece, [])
            rare = math.log(1 + (len(self._length) - len(found) + 0.5) / (len(found) + 0.5))   # 드문 조각일수록 크다
            for chunk_id, count in found:
                long = 1 - B + B * self._length[chunk_id] / self._average   # 긴 청크일수록 크다
                score[chunk_id] += rare * count * (K1 + 1) / (count + K1 * long)
        found_ids = score if keep is None else filter(keep, score)
        return sorted(found_ids, key=lambda chunk_id: (-score[chunk_id], chunk_id))[:top_k]
