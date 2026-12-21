from uuid import uuid4

from langchain_chroma import Chroma


def build_store(chunks, emb):
    """호출마다 독립된 메모리 컬렉션에 청크를 색인한다."""
    store = Chroma(
        collection_name=f"rfp-{uuid4().hex}",
        embedding_function=emb,
        collection_metadata={"hnsw:space": "cosine"},
    )
    for start in range(0, len(chunks), 256):
        store.add_documents(chunks[start:start + 256])
    return store
