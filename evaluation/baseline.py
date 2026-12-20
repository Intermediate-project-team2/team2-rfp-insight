"""서비스와 문서 후보 검색의 소요 시간을 측정하고 공통 검색 결과를 반환한다."""

from src.retrieval.contract import RetrievedChunk
from src.retrieval.rfp_search import format_context, get_retriever


def search_chroma(store, question, filters, timing, *, threshold):
    """기존 검색 조건을 그대로 사용하고 cosine distance를 유사도로 변환한다."""
    with timing.stage("filter"):
        if "doc_id" in filters:
            if len(filters) != 1:
                raise ValueError("doc_id와 다른 필터의 조합은 지원하지 않습니다.")
            kwargs = {"k": timing.k, "filter": filters}
        else:
            kwargs = get_retriever(store, timing.k, threshold=threshold, **filters).search_kwargs
    with timing.stage("embedding_and_search"):
        pairs = store.similarity_search_with_score(question, **kwargs)
    with timing.stage("formatting"):
        if timing.purpose == "service":
            format_context([doc for doc, _ in pairs])
        return [
            RetrievedChunk(chunk_id=doc.metadata["chunk_id"], doc_id=doc.metadata["doc_id"],
                           text=doc.page_content, page_start=doc.metadata["page"],
                           page_end=doc.metadata.get("page_end", doc.metadata["page"]), score=1 - distance)
            for doc, distance in pairs
        ]
