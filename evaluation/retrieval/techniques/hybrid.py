"""하이브리드 검색기. 벡터 검색이 찾은 parent 뒤에 BM25가 찾은 parent를 붙인다.

팀의 다른 검색기와 같은 방법(src/retrieval/contract.py의 Retriever)으로 부르므로, 검색기를 받는 코드에 그대로 넣을 수 있다.
설정 파일로 켜는 기능은 아직 없다. 코드에서 이렇게 만든다.

    retriever = hybrid_builder(settings, rows, n_bm25=4)(store)
    chunks = await retriever.retrieve("질문", top_k=8)   # 벡터 검색 4개 + BM25 4개
"""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from evaluation.retrieval.techniques.bm25 import BM25
from evaluation.retrieval.techniques.combine import append_new, to_parents
from src.config import ConfigurationError, Settings
from src.retrieval.chroma_retriever import ChromaRetriever, ParentChildRetriever
from src.retrieval.contract import RetrievedChunk, Retriever
from src.retrieval.factory import read_parents
from src.vectorstore.documents import document_aliases

if TYPE_CHECKING:
    from langchain_chroma import Chroma


class HybridRetriever:
    def __init__(
        self,
        vector: Retriever,
        bm25: BM25,
        parent_of: Mapping[str, RetrievedChunk],
        candidate_k: int,
        n_bm25: int,
        aliases: Mapping[str, str] | None = None,
    ):
        """vector는 parent를 돌려주는 벡터 검색기, bm25는 child로 만든 BM25, parent_of는 child의 chunk_id → parent다.

        candidate_k는 BM25가 찾을 child 수, n_bm25는 BM25로 붙일 parent 수, aliases는 중복 공고 번호 → 대표 공고 번호다.
        """
        self._vector = vector
        self._bm25 = bm25
        self._parent_of = parent_of
        self._parent_id_of = {child_id: parent.chunk_id for child_id, parent in parent_of.items()}
        self._parents = {parent.chunk_id: parent for parent in parent_of.values()}
        self._candidate_k = candidate_k
        self._n_bm25 = n_bm25
        self._aliases = dict(aliases or {})

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 8
    ) -> list[RetrievedChunk]:
        """parent를 최대 top_k개 돌려준다. top_k는 전체 수이고, 그중 n_bm25개가 BM25의 몫이다.

        벡터 검색이 찾은 것이 앞에 오고 score도 그대로다. BM25의 점수는 벡터 검색의 점수와 단위가 달라 비교할 수 없으므로,
        BM25로 붙인 parent의 score는 0이다. 어느 한쪽이 모자라도 다른 쪽으로 채우지 않는다.
        """
        n_vector = top_k - self._n_bm25
        if n_vector < 1:
            raise ValueError(f"top_k({top_k})는 BM25로 붙일 수({self._n_bm25})보다 커야 합니다. top_k는 전체 parent 수입니다.")
        vector = await self._vector.retrieve(query, doc_ids, n_vector)
        found = {chunk.chunk_id: chunk for chunk in vector}
        child_ids = self._bm25.search(query, self._candidate_k, self._only_in(doc_ids))
        chosen = append_new(list(found), to_parents(child_ids, self._parent_id_of), n_vector, self._n_bm25)
        return [found.get(i) or self._parents[i].model_copy(update={"score": 0.0}) for i in chosen]

    def _only_in(self, doc_ids: list[str] | None) -> Callable[[str], bool] | None:
        """고른 공고의 child인지 확인하는 함수. None이면 전체 공고에서 찾는다."""
        if doc_ids is None:
            return None
        wanted = {self._aliases.get(doc_id, doc_id) for doc_id in doc_ids}
        return lambda child_id: self._parent_of[child_id].doc_id in wanted


def hybrid_builder(settings: Settings, rows: list[dict], n_bm25: int) -> Callable[["Chroma"], HybridRetriever]:
    """연 색인(store)을 넣으면 하이브리드 검색기를 만드는 함수를 돌려준다. rows는 [chunking] path의 child 청크 파일이다.

    src/retrieval/factory.py의 retriever_builder와 쓰는 방법이 같다. BM25도 벡터 색인처럼 머리말(기관명, 사업명)까지 넣어 찾는다.
    """
    if settings.parent_child is None:
        raise ConfigurationError(f"하이브리드 검색에는 설정 파일({settings.config_file.name})의 [parent_child]가 필요합니다.")
    aliases = document_aliases((row["doc_id"], row.get("duplicate_doc_ids", [])) for row in rows)
    parent_of = read_parents(settings, rows)
    candidate_k = settings.parent_child.candidate_k
    bm25 = BM25({row["chunk_id"]: row["text"] for row in rows})
    return lambda store: HybridRetriever(
        ParentChildRetriever(ChromaRetriever(store, aliases), parent_of, candidate_k),
        bm25, parent_of, candidate_k, n_bm25, aliases)
