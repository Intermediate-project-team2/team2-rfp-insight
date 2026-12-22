"""Docker 없이 디스크 색인 재사용과 실패 처리를 검사한다."""

from dataclasses import replace
from unittest.mock import Mock

import chromadb
import pytest
from langchain_core.documents import Document

from src.embeddings.demo_embeddings import DemoEmbeddings
from src.vectorstore.chroma import IndexSpec, IndexUnavailable, index_documents, open_store

SPEC = IndexSpec("test-rfp", "DemoEmbeddings", "a" * 64, 1, "demo", "structure_v2")
CHUNKS = [Document(id="c1", page_content="[사업]\n예산", metadata={"doc_id": "A"})]


def test_reopen_without_document_embedding(tmp_path):
    emb = DemoEmbeddings()
    emb.embed_documents = Mock(wraps=emb.embed_documents)
    with chromadb.PersistentClient(path=str(tmp_path)) as client:
        with pytest.raises(IndexUnavailable, match="색인 없음"):
            open_store(client, SPEC, emb)
        assert client.count_collections() == 0
        assert index_documents(client, SPEC, CHUNKS, emb)
    with chromadb.PersistentClient(path=str(tmp_path)) as client:
        assert not index_documents(client, SPEC, CHUNKS, emb)
        store = open_store(client, SPEC, emb)
        assert store.similarity_search("예산", k=1)[0].metadata["doc_id"] == "A"
        emb.embed_documents.assert_called_once()
        for other in (replace(SPEC, source_sha256="b" * 64), replace(SPEC, model="other"),
                      replace(SPEC, provider="openai")):
            assert other.name != SPEC.name
            with pytest.raises(IndexUnavailable, match="색인 없음"):
                open_store(client, other, emb)
        collection = client.get_collection(SPEC.name)
        collection.modify(metadata={**collection.metadata, "embedding_dimension": 7})
        with pytest.raises(IndexUnavailable, match="차원"):
            open_store(client, SPEC, emb)


def test_partial_index_never_reused(tmp_path):
    emb = DemoEmbeddings()
    emb.embed_documents = Mock(side_effect=RuntimeError("interrupted"))
    with chromadb.PersistentClient(path=str(tmp_path)) as client:
        with pytest.raises(RuntimeError, match="interrupted"):
            index_documents(client, SPEC, CHUNKS, emb)
        with pytest.raises(IndexUnavailable, match="완료되지"):
            open_store(client, SPEC, emb)
        with pytest.raises(IndexUnavailable, match="완료되지"):
            index_documents(client, SPEC, CHUNKS, emb)
        emb.embed_documents.assert_called_once()


def test_separate_process_reuses_index(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    program = """
import sys
import chromadb
from langchain_core.documents import Document
from src.embeddings.demo_embeddings import DemoEmbeddings
from src.vectorstore.chroma import IndexSpec, index_documents, open_store

class QueryOnly(DemoEmbeddings):
    def embed_documents(self, texts):
        raise AssertionError("문서를 재임베딩했습니다.")

spec = IndexSpec("reopen", "demo", "b" * 64, 1, "demo", "structure_v2")
chunks = [Document(id="one", page_content="[공고]\\n예산", metadata={"doc_id": "A"})]
with chromadb.PersistentClient(path="index") as client:
    if sys.argv[1] == "write":
        assert index_documents(client, spec, chunks, DemoEmbeddings())
    else:
        assert not index_documents(client, spec, chunks, QueryOnly())
        assert open_store(client, spec, QueryOnly()).similarity_search("예산")[0].id == "one"
"""
    for mode in ("write", "read"):
        subprocess.run([sys.executable, "-c", program, mode], cwd=tmp_path,
                       env={**os.environ, "PYTHONPATH": str(root)}, check=True, timeout=45)


def test_api_connects_without_indexing(tmp_path, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from src import main
    from src.config import load_settings
    from src.vectorstore import chroma

    env = tmp_path / "server.env"
    env.write_text("")
    settings = replace(load_settings(env), data_dir=tmp_path, database_url="test",
                       session_secret="x" * 32, chroma_host="chroma", chroma_port=8000)
    monkeypatch.setattr(main, "load_settings", lambda: settings)
    monkeypatch.setattr(main, "create_engine", lambda _: AsyncMock())
    monkeypatch.setattr(main, "check_connection", AsyncMock())
    monkeypatch.setattr(main, "upgrade_to_head", AsyncMock())
    monkeypatch.setattr(main, "create_session_factory", Mock())
    monkeypatch.setattr(main, "create_checkpointer_pool", MagicMock())
    monkeypatch.setattr(main, "AsyncPostgresSaver", Mock(return_value=AsyncMock()))
    client = Mock()
    connect = Mock(return_value=client)
    monkeypatch.setattr(chroma.chromadb, "HttpClient", connect)

    async def run():
        app = main.create_app(graph_builder=Mock())
        async with app.router.lifespan_context(app):
            assert app.state.chroma_client is client
            connect.assert_called_once_with(host="chroma", port=8000)
            client.heartbeat.assert_called_once()
            client.create_collection.assert_not_called()
        client.close.assert_called_once()

    asyncio.run(run())
