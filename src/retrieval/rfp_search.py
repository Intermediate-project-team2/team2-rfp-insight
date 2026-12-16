import re
from difflib import SequenceMatcher
from unicodedata import normalize
from src.pipelines.rfp_settings import TOP_K


def matches(hint, value):
    if hint is None:
        return True
    def clean(text):
        return re.sub(r"[\W_]", "", normalize("NFKC", text).casefold())
    a, b = clean(hint), clean(value)
    return bool(a) and (a in b or SequenceMatcher(None, a, b).ratio() >= 0.75)


def get_retriever(store, k=TOP_K, agency=None, title=None):
    """4. 기본 검색에는 k만 전달한다. 필터는 선택 사항이다."""
    if k < 1:
        raise ValueError("k는 1 이상이어야 합니다.")
    kwargs = {"k": k}
    if agency is not None or title is not None:
        def keep(doc):
            return (matches(agency, doc.metadata["agency"])
                    and matches(title, doc.metadata["title"]))
        kwargs["filter"] = keep
    return store.as_retriever(search_kwargs=kwargs)


def format_context(results):
    """5. LLM 담당자에게 전달할 출처 포함 본문."""
    parts = []
    for doc in results:
        m = doc.metadata
        source = f"{m['doc_id']} | {m['agency']} | {m['title']} | p.{m['page']}"
        parts.append(f"[{source}]\n{doc.page_content}")
    return "\n\n".join(parts)
