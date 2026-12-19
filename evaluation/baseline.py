"""페이지 단위 샘플 청크를 원본 조회표와 Chroma 공통 검색 결과에 연결한다."""

from .chunk_lookup import ChunkLookup
from src.retrieval.contract import RetrievedChunk
from src.retrieval.rfp_search import format_context, get_retriever


def prepare_sample(chunks):
    """색인 전에 ID를 부여하고 같은 청크의 페이지 내 문자 범위를 보존한다."""
    rows = []
    for index, chunk in enumerate(chunks):
        meta = chunk.metadata
        doc, page, start = meta["doc_id"], meta["page"], meta["start_index"]
        text = chunk.page_content
        meta.setdefault("chunk_id", f"{doc}:p{page}:{start}:{index}")
        rows.append(dict(chunk_id=meta["chunk_id"], doc_id=doc, method="recursive",
                         text=text, pages=[page], spans=[["", page, start, start + len(text)]]))
    return ChunkLookup(rows)


def search_chroma(store, question, filters, timing):
    """기존 검색 조건을 그대로 사용하고 cosine distance를 유사도로 변환한다."""
    with timing.stage("filter"):
        if "doc_id" in filters:
            if len(filters) != 1:
                raise ValueError("doc_id와 다른 필터의 조합은 지원하지 않습니다.")
            kwargs = {"k": timing.k, "filter": filters}
        else:
            kwargs = get_retriever(store, timing.k, **filters).search_kwargs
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
