"""검색 결과에 기관명, 사업명과 페이지 출처를 붙여 LLM에 넘길 글로 만든다."""

from src.retrieval.contract import RetrievedChunk


def format_context(results: list[RetrievedChunk], documents: dict) -> str:
    """검색 본문에 기관명, 사업명과 페이지 출처를 한 번만 붙인다."""
    parts = []
    for hit in results:
        meta = documents[hit.doc_id]
        source = f"{hit.doc_id} | {meta['agency']} | {meta['title']} | p.{hit.page_start}"
        if hit.page_end != hit.page_start:
            source += f"-{hit.page_end}"
        parts.append(f"[{source}]\n{hit.text}")
    return "\n\n".join(parts)
