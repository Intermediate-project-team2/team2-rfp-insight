"""이미 색인된 코사인 거리 Chroma 저장소를 검색한다. parent-child 검색은 그 결과를 parent로 바꾼다."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from src.retrieval.contract import RetrievedChunk, Retriever, Span
from src.vectorstore.documents import structure_body


if TYPE_CHECKING:
    from langchain_chroma import Chroma
    from langchain_core.documents import Document


def _check_top_k(top_k: int) -> None:
    if type(top_k) is not int or top_k < 1:
        raise ValueError("top_k는 양의 정수여야 합니다.")


def to_retrieved_chunk(document: "Document", score: float, spans: list[Span]) -> RetrievedChunk:
    """structure_documents가 만든 Document(색인에서 꺼낸 것도 같다)를 검색 결과로 바꾼다. 머리말은 뺀다."""
    meta = document.metadata
    return RetrievedChunk(
        chunk_id=meta["chunk_id"], doc_id=meta["doc_id"],
        text=structure_body(document.page_content),
        page_start=meta["page"], page_end=meta["page_end"],
        score=score, spans=spans,
    )


class ChromaRetriever:
    def __init__(
        self,
        store: "Chroma",
        aliases: Mapping[str, str] | None = None,
        spans: Mapping[str, list[Span]] | None = None,
    ):
        """spans는 chunk_id → 청크 파일의 spans. 색인에는 없는 값이라 받아서 검색 결과에 붙인다. None이면 붙이지 않는다."""
        self._store = store
        self._aliases = dict(aliases or {})
        self._spans = spans

    async def _search(self, query: str, top_k: int, where: dict | None) -> list[tuple["Document", float]]:
        return await self._store.asimilarity_search_with_score(query, k=top_k, filter=where)

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        _check_top_k(top_k)
        where = None
        if doc_ids is not None:
            if not doc_ids:
                return []
            ids = list(dict.fromkeys(self._aliases.get(d, d) for d in doc_ids))
            where = {"doc_id": {"$in": ids}}
        pairs = await self._search(query, top_k, where)
        results = []
        for doc, distance in pairs:
            chunk_id = doc.metadata["chunk_id"]
            if self._spans is not None and chunk_id not in self._spans:
                # 색인과 청크 파일이 어긋났다. 시작 page로 조용히 넘기지 않는다.
                raise ValueError(f"색인에는 있고 청크 파일에는 없는 chunk입니다: {chunk_id}")
            spans = self._spans[chunk_id] if self._spans is not None else []
            results.append(to_retrieved_chunk(doc, 1 - distance, spans))
        return results


class ParentChildRetriever:
    """작은 child 청크로 찾고, 그 child가 속한 큰 parent 청크를 돌려준다.

    child는 질문과 정확히 맞추기 위한 것이고, 답변에는 앞뒤 내용이 있는 parent를 쓴다.
    """

    def __init__(self, children: Retriever, parent_of: Mapping[str, RetrievedChunk], candidate_k: int):
        """children은 child 색인의 검색기, parent_of는 child의 chunk_id → parent다. parent의 score는 쓰지 않는다."""
        self._children = children
        self._parent_of = parent_of
        self._candidate_k = candidate_k

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        """child를 candidate_k개 찾아 서로 다른 parent를 최대 top_k개 돌려준다.

        parent의 score는 그 parent의 child 중 가장 높은 score다. child가 score 순으로 오므로 처음 나온 child의 값이다.
        parent가 top_k개보다 적어도 child를 더 찾아 채우지 않는다.
        """
        _check_top_k(top_k)
        found: dict[str, RetrievedChunk] = {}
        for child in await self._children.retrieve(query, doc_ids, self._candidate_k):
            parent = self._parent_of.get(child.chunk_id)
            if parent is None:
                raise ValueError(f"색인에는 있고 청크 파일에는 없는 child chunk입니다: {child.chunk_id}")
            if parent.chunk_id not in found:
                found[parent.chunk_id] = parent.model_copy(update={"score": child.score})
        return list(found.values())[:top_k]
