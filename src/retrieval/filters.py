"""기관명·사업명 힌트로 검색할 공고(doc_id)의 범위를 정한다."""

import re
from difflib import SequenceMatcher
from unicodedata import normalize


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

