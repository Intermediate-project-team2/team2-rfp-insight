from langchain_core.vectorstores import InMemoryVectorStore
from src.embeddings.rfp_openai import create_embeddings


def build_store(chunks, emb=None):
    """3. 데모 시작 시 한 번만 실행한다."""
    if emb is None:
        emb = create_embeddings()
    store = InMemoryVectorStore.from_documents(chunks, emb)
    return store
