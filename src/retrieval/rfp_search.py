import re
from difflib import SequenceMatcher
from unicodedata import normalize

from src.retrieval.contract import RetrievedChunk


def matches(hint, value, threshold):
    if hint is None:
        return True
    def clean(text):
        return re.sub(r"[\W_]", "", normalize("NFKC", text).casefold())
    a, b = clean(hint), clean(value)
    return bool(a) and (a in b or SequenceMatcher(None, a, b).ratio() >= threshold)


def filter_doc_ids(documents, *, threshold, agency=None, title=None):
    """문서별 메타데이터에서 검색 범위를 정한다. None은 전체, []는 일치 없음이다."""
    if agency is None and title is None:
        return None
    return [
        doc_id for doc_id, meta in documents.items()
        if matches(agency, meta["agency"], threshold)
        and matches(title, meta["title"], threshold)
    ]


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
