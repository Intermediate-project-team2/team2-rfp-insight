import re
from difflib import SequenceMatcher
from unicodedata import normalize
from src.pipelines.rfp_settings import default_top_k


def matches(hint, value):
    if hint is None:
        return True
    def clean(text):
        return re.sub(r"[\W_]", "", normalize("NFKC", text).casefold())
    a, b = clean(hint), clean(value)
    return bool(a) and (a in b or SequenceMatcher(None, a, b).ratio() >= 0.75)


def get_retriever(store, k=None, agency=None, title=None):
    """기본 검색에는 k만 전달한다. 필터는 선택 사항이다."""
    if k is None:
        k = default_top_k()
    if k < 1:
        raise ValueError("k는 1 이상이어야 합니다.")
    kwargs = {"k": k}
    if agency is not None or title is not None:
        # 동일 문서의 모든 청크는 기관명과 제목을 공유한다.
        documents = {
            meta["doc_id"]: meta
            for meta in store.get(include=["metadatas"])["metadatas"]
        }
        ids = [
            doc_id for doc_id, meta in documents.items()
            if matches(agency, meta["agency"]) and matches(title, meta["title"])
        ]
        # Chroma는 빈 $in을 허용하지 않고 로더는 빈 문서 ID를 거부한다.
        kwargs["filter"] = {"doc_id": {"$in": ids or [""]}}
    return store.as_retriever(search_kwargs=kwargs)


def format_context(results):
    """LLM 담당자에게 전달할 출처 포함 본문."""
    parts = []
    for doc in results:
        m = doc.metadata
        source = f"{m['doc_id']} | {m['agency']} | {m['title']} | p.{m['page']}"
        if m.get("page_end", m["page"]) != m["page"]:
            source += f"-{m['page_end']}"
        parts.append(f"[{source}]\n{doc.page_content}")
    return "\n\n".join(parts)
