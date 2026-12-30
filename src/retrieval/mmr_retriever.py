"""요청마다 Child 후보와 벡터를 한 번에 검색한다."""

import asyncio
from collections.abc import Mapping
from typing import TYPE_CHECKING

from langchain_core.documents import Document

from src.retrieval.chroma_retriever import ChromaRetriever
from src.retrieval.mmr import mmr_select

if TYPE_CHECKING:
    from langchain_chroma import Chroma


class MMRRetriever(ChromaRetriever):
    def __init__(self, store: "Chroma", aliases: Mapping[str, str], fetch_k: int, lambda_mult: float):
        super().__init__(store, aliases)
        self._fetch_k = fetch_k
        self._lambda_mult = lambda_mult

    async def _search(self, query: str, top_k: int, where: dict | None) -> list[tuple[Document, float]]:
        return await asyncio.to_thread(self._select_children, query, top_k, where)

    def _select_children(self, query: str, top_k: int, where: dict | None) -> list[tuple[Document, float]]:
        embeddings = self._store.embeddings
        if embeddings is None:
            raise ValueError("MMR 검색에는 질문 임베딩 모델이 필요합니다.")
        # LangChain의 similarity_search_with_score는 후보 벡터를 반환하지 않는다.
        result = self._store._collection.query(
            query_embeddings=[embeddings.embed_query(query)],
            n_results=self._fetch_k,
            where=where,
            include=["documents", "metadatas", "distances", "embeddings"],
        )
        if not result["ids"][0]:
            return []
        distances = result["distances"][0]
        indices = mmr_select([1 - d for d in distances], result["embeddings"][0], top_k, self._lambda_mult)
        # ParentChildRetriever는 처음 만난 Child의 점수를 Parent 점수로 사용한다.
        return [
            (Document(page_content=result["documents"][0][i], metadata=result["metadatas"][0][i]), distances[i])
            for i in sorted(indices)
        ]
