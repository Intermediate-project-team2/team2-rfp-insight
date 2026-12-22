"""이미 색인된 코사인 거리 Chroma 저장소를 검색한다."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from src.retrieval.contract import RetrievedChunk
from src.vectorstore.documents import structure_body


if TYPE_CHECKING:
    from langchain_chroma import Chroma


class ChromaRetriever:
    def __init__(self, store: "Chroma", aliases: Mapping[str, str] | None = None):
        self._store = store
        self._aliases = dict(aliases or {})

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        if type(top_k) is not int or top_k < 1:
            raise ValueError("top_k는 양의 정수여야 합니다.")
        where = None
        if doc_ids is not None:
            if not doc_ids:
                return []
            ids = list(dict.fromkeys(self._aliases.get(d, d) for d in doc_ids))
            where = {"doc_id": {"$in": ids}}
        pairs = await self._store.asimilarity_search_with_score(query, k=top_k, filter=where)
        results = []
        for doc, distance in pairs:
            meta = doc.metadata
            results.append(RetrievedChunk(
                chunk_id=meta["chunk_id"], doc_id=meta["doc_id"],
                text=structure_body(doc.page_content),
                page_start=meta["page"], page_end=meta["page_end"],
                score=1 - distance,
            ))
        return results
