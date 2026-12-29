"""구조 기반 청크를 검색과 평가가 함께 사용하는 Chroma 입력으로 변환한다."""

from collections.abc import Iterable

from langchain_core.documents import Document

from src.chunking.embedding_input import to_records


def structure_body(text: str) -> str:
    """첫 줄의 머리말만 제외하고 원문 줄바꿈을 유지한다."""
    body = text.partition("\n")[2]
    if not body.strip():
        raise ValueError("청크 본문 누락")
    return body


def document_aliases(documents: Iterable[tuple[str, list[str]]]) -> dict[str, str]:
    aliases = {}
    for canonical, duplicates in documents:
        for doc_id in [canonical, *duplicates]:
            if aliases.setdefault(doc_id, canonical) != canonical:
                raise ValueError(f"대표 문서 충돌 {doc_id}")
    return aliases


def structure_documents(rows: list[dict], method: str | None) -> list[Document]:
    """이미 청킹된 본문과 머리말, 원본 ID, 출처를 유지한다.

    method는 설정의 chunking.method이고, 모든 행이 이 값이어야 한다. parent 청크처럼 그 설정이 가리키지 않는 파일은 None을 넣어 대조하지 않는다.
    """
    if not rows:
        raise ValueError("색인할 청크가 없습니다.")
    documents = []
    for row in rows:
        if method is not None and row.get("method") != method:
            raise ValueError(f"설정의 chunking.method({method})와 다른 청크가 있습니다: {row.get('method')}")
        for field in ("doc_id", "org", "biz", "page_start", "page_end"):
            if row.get(field) is None:
                raise ValueError(f"검색 메타데이터 누락: {field}")
    for record in to_records(rows, skip_empty=False):
        meta = record["metadata"]
        structure_body(record["text"])
        documents.append(Document(
            id=record["id"],
            page_content=record["text"],
            metadata={
                "chunk_id": record["id"], "doc_id": meta["doc_id"],
                "page": meta["page_start"], "page_end": meta["page_end"],
                "agency": meta["org"], "title": meta["biz"],
            },
        ))
    return documents
