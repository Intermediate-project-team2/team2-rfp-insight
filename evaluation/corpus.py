"""질문셋마다 검색할 문서 범위. 검색 평가와 답변 생성이 같은 범위를 쓰도록 여기서만 정한다.

V0는 질문을 만들 때 쓴 문서 10건에서만, V1은 전체 문서에서 찾는다.
색인은 둘 다 전체 문서로 만든 것 하나를 쓴다. V0용으로 따로 임베딩하지 않고 검색할 때 문서 번호로 거른다.
"""

from src.retrieval.contract import RetrievedChunk, Retriever

# data/evaluation/v0/README.md에 적힌 V0 대표 문서 10건
V0_DOC_IDS = ("R001", "R008", "R013", "R018", "R026", "R036", "R064", "R068", "R087", "R092")


def search_doc_ids(question_set: str) -> list[str] | None:
    """검색할 문서 번호. None은 전체 문서다."""
    return list(V0_DOC_IDS) if question_set == "V0" else None


class ScopedRetriever:
    """질문셋의 문서 범위 안에서만 찾는다. doc_ids를 함께 주면 둘 다에 있는 문서에서 찾는다."""

    def __init__(self, retriever: Retriever, question_set: str):
        self._retriever = retriever
        self._scope = search_doc_ids(question_set)

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4
    ) -> list[RetrievedChunk]:
        if self._scope is not None:
            doc_ids = self._scope if doc_ids is None else [d for d in doc_ids if d in self._scope]
        return await self._retriever.retrieve(query, doc_ids=doc_ids, top_k=top_k)
