"""하이브리드 검색기. 벡터 검색과 BM25가 각각 child를 찾고, 둘을 합쳐 parent를 돌려준다.

팀의 다른 검색기와 같은 방법(src/retrieval/contract.py의 Retriever)으로 부르므로, 검색기를 받는 코드에 그대로 넣을 수 있다.
설정 파일로 켜는 기능은 아직 없다. 코드에서 이렇게 만든다.

    retriever = hybrid_builder(settings, rows, n_bm25=4)(store)
    chunks = await retriever.retrieve("질문", top_k=8)   # 벡터 검색 4개 + BM25 4개

합치는 방법은 method로 고른다(아래 METHODS). 적지 않으면 벡터 검색을 앞에 둔다.
top_k는 돌려줄 전체 수다. 61~63번 설정 파일의 top_k(4)는 벡터 검색의 수라서, 그대로 넣지 않고 8을 넣어야 그 실험과 같아진다.
"""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from evaluation.retrieval.techniques.bm25 import BM25
from evaluation.retrieval.techniques.combine import append_new, mix_ranks, to_parents
from src.config import ConfigurationError, Settings
from src.retrieval.chroma_retriever import ChromaRetriever
from src.retrieval.contract import RetrievedChunk, Retriever
from src.retrieval.factory import read_parents
from src.vectorstore.documents import document_aliases

if TYPE_CHECKING:
    from langchain_chroma import Chroma

METHODS = (
    "vector_first",   # 벡터 검색을 앞에 두고 BM25를 뒤에 붙인다(61번 실험)
    "bm25_first",     # BM25를 앞에 두고 벡터 검색을 뒤에 붙인다(62번 실험)
    "rrf",            # 두 검색의 child 순위를 섞어 앞에서부터 고른다(63번 실험)
)


class HybridRetriever:
    def __init__(
        self,
        children: Retriever,
        bm25: BM25,
        parent_of: Mapping[str, RetrievedChunk],
        candidate_k: int,
        n_bm25: int = 4,
        method: str = "vector_first",
        aliases: Mapping[str, str] | None = None,
    ):
        """children은 child를 돌려주는 벡터 검색기, bm25는 child로 만든 BM25, parent_of는 child의 chunk_id → parent다.

        candidate_k는 두 검색이 각각 찾을 child 수, aliases는 중복 공고 번호 → 대표 공고 번호다.
        n_bm25는 parent 중 BM25의 몫이다. "rrf"는 몫을 나누지 않으므로 n_bm25를 쓰지 않는다.
        """
        if n_bm25 < 0:
            raise ValueError(f"n_bm25({n_bm25})는 0 이상이어야 합니다.")
        if method not in METHODS:
            raise ValueError(f"method({method})는 {', '.join(METHODS)} 중 하나여야 합니다.")
        self._children = children
        self._bm25 = bm25
        self._parent_of = parent_of
        self._parent_id_of = {child_id: parent.chunk_id for child_id, parent in parent_of.items()}
        self._parents = {parent.chunk_id: parent for parent in parent_of.values()}
        self._candidate_k = candidate_k
        self._n_bm25 = n_bm25
        self._method = method
        self._aliases = dict(aliases or {})

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 8
    ) -> list[RetrievedChunk]:
        """parent를 최대 top_k개 돌려준다. top_k는 전체 수이고, 어느 한쪽이 모자라도 다른 쪽으로 채우지 않는다.

        score가 큰 순서가 되도록 이렇게 정했다. BM25의 점수는 벡터 검색의 점수와 단위가 달라 함께 쓸 수 없다.
        "vector_first"는 벡터 검색의 점수를 그대로 두고 BM25로 붙인 parent는 0으로 한다. 나머지는 1 / 순위다.
        벡터 검색의 점수가 음수면 0보다 작아 순서가 맞지 않지만, 61번 실험의 60문항에는 그런 경우가 없었다.
        """
        least = 1 if self._method == "rrf" else self._n_bm25 + 1
        if top_k < least:
            raise ValueError(f"top_k({top_k})는 {least} 이상이어야 합니다. "
                             "top_k는 벡터 검색의 몫이 아니라 전체 parent 수입니다(벡터 검색 4개 + BM25 4개면 8).")
        found = await self._children.retrieve(query, doc_ids, self._candidate_k)
        for child in found:
            if child.chunk_id not in self._parent_of:
                raise ValueError(f"색인에는 있고 청크 파일에는 없는 child chunk입니다: {child.chunk_id}")
        bm25 = self._bm25.search(query, self._candidate_k, self._only_in(doc_ids))
        chosen = self._choose([child.chunk_id for child in found], bm25, top_k)
        if self._method == "vector_first":
            # parent의 점수는 그 parent의 child 중 가장 앞선 것의 점수다(ParentChildRetriever와 같다)
            best = {self._parent_id_of[child.chunk_id]: child.score for child in reversed(found)}
            n_vector = top_k - self._n_bm25
            scores = [best.get(i, 0.0) for i in chosen[:n_vector]] + [0.0] * len(chosen[n_vector:])
        else:
            scores = [1 / rank for rank in range(1, len(chosen) + 1)]
        return [self._parents[i].model_copy(update={"score": s}) for i, s in zip(chosen, scores)]

    def _choose(self, vector: list[str], bm25: list[str], top_k: int) -> list[str]:
        """두 검색이 찾은 child 번호로 parent 번호를 고른다."""
        if self._method == "rrf":
            return to_parents(mix_ranks([vector, bm25]), self._parent_id_of)[:top_k]
        n_vector = top_k - self._n_bm25
        vector, bm25 = to_parents(vector, self._parent_id_of), to_parents(bm25, self._parent_id_of)
        if self._method == "bm25_first":
            return append_new(bm25, vector, self._n_bm25, n_vector)
        return append_new(vector, bm25, n_vector, self._n_bm25)

    def _only_in(self, doc_ids: list[str] | None) -> Callable[[str], bool] | None:
        """고른 공고의 child인지 확인하는 함수. None이면 전체 공고에서 찾는다."""
        if doc_ids is None:
            return None
        wanted = {self._aliases.get(doc_id, doc_id) for doc_id in doc_ids}
        return lambda child_id: self._parent_of[child_id].doc_id in wanted


def hybrid_builder(
    settings: Settings, rows: list[dict], n_bm25: int = 4, method: str = "vector_first"
) -> Callable[["Chroma"], HybridRetriever]:
    """연 색인(store)을 넣으면 하이브리드 검색기를 만드는 함수를 돌려준다. rows는 [chunking] path의 child 청크 파일이다.

    src/retrieval/factory.py의 retriever_builder와 쓰는 방법이 같다. BM25도 벡터 색인처럼 머리말(기관명, 사업명)까지 넣어 찾는다.
    """
    if settings.parent_child is None:
        raise ConfigurationError(f"하이브리드 검색에는 설정 파일({settings.config_file.name})의 [parent_child]가 필요합니다.")
    aliases = document_aliases((row["doc_id"], row.get("duplicate_doc_ids", [])) for row in rows)
    parent_of = read_parents(settings, rows)
    bm25 = BM25({row["chunk_id"]: row["text"] for row in rows})
    return lambda store: HybridRetriever(
        ChromaRetriever(store, aliases), bm25, parent_of, settings.parent_child.candidate_k, n_bm25, method, aliases)
