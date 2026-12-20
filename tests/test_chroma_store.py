from langchain_core.documents import Document

from src.embeddings.rfp_demo import DemoEmbeddings
from src.retrieval.rfp_search import get_retriever
from src.vectorstore.memory import build_store


def test_chroma_isolation_and_filters():
    first = Document(page_content="예산", metadata={
        "doc_id": "a", "agency": "서울시", "title": "도로 정비",
    })
    second = Document(page_content="공사", metadata={
        "doc_id": "b", "agency": "부산시", "title": "도로 건설",
    })
    store = build_store([first, second], DemoEmbeddings())
    other = build_store([second], DemoEmbeddings())
    assert get_retriever(store, 1, threshold=0.75).invoke("예산")[0].metadata == first.metadata
    assert get_retriever(other, 1, threshold=0.75).invoke("예산")[0].metadata == second.metadata
    filtered = get_retriever(store, 1, threshold=0.75, agency="부 산", title="도로건설")
    assert filtered.invoke("예산")[0].metadata == second.metadata
    assert get_retriever(store, 1, threshold=0.75, agency="서울", title="건설").invoke("예산") == []


def test_metadata_similarity_threshold():
    from src.retrieval.rfp_search import matches

    assert matches("서울시청", "서울시장", 0.75)
    assert not matches("서울시청", "서울시장", 0.8)
    assert matches("서울", "서울시청", 1.0)
