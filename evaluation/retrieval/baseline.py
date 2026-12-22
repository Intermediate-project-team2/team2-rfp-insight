"""평가 조건을 검색 계약으로 변환하고 요청 시간을 측정한다."""

from src.retrieval.contract import Retriever
from src.retrieval.context import format_context
from src.retrieval.filters import filter_doc_ids


async def search_chroma(retriever: Retriever, question, filters, timing, *, documents, threshold):
    with timing.stage("filter"):
        if "doc_id" in filters:
            if len(filters) != 1:
                raise ValueError("doc_id와 다른 필터의 조합은 지원하지 않습니다.")
            doc_ids = [filters["doc_id"]]
        else:
            doc_ids = filter_doc_ids(documents, threshold=threshold, **filters)
    with timing.stage("embedding_and_search"):
        hits = await retriever.retrieve(question, doc_ids=doc_ids, top_k=timing.k)
    with timing.stage("formatting"):
        if timing.purpose == "service":
            format_context(hits, documents)
    return hits
