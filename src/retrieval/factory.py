"""서버와 평가가 쓰는 실제 검색기를 만든다. 이미 만든 Chroma 색인만 열고, 문서를 새로 임베딩하지 않는다."""

import logging

from src.chunking.embedding_input import read_structure
from src.config import ConfigurationError, Settings
from src.embeddings.openai_embeddings import create_embeddings
from src.retrieval.chroma_retriever import ChromaRetriever
from src.vectorstore.chroma import open_store
from src.vectorstore.documents import document_aliases, structure_documents
# 색인 CLI(src/pipelines/rag/build_index.py)도 이 함수로 같은 색인 이름을 만든다.
from src.vectorstore.index import index_spec

logger = logging.getLogger(__name__)

# RFP_DATA_DIR 기준. 색인 CLI(src/pipelines/rag/build_index.py)의 기본 입력과 같은 파일이다.
STRUCTURE_FILE = "processed/structure_chunks.jsonl"

__all__ = ["STRUCTURE_FILE", "create_retriever", "index_spec"]


def create_retriever(settings: Settings, client) -> ChromaRetriever:
    """client는 Chroma 서버 연결(src/vectorstore/chroma.py의 create_client)이다. 닫는 것은 부른 쪽이 한다.

    색인 이름에 청크 파일의 해시와 청크 수가 들어가므로, 색인할 때 쓴 청크 파일을 읽어야 색인을 찾을 수 있다.
    색인이 없거나 맞지 않으면 IndexUnavailable, 필요한 설정이나 파일이 없으면 ConfigurationError다.
    """
    embeddings = create_embeddings(settings.embedding, settings.openai_api_key, settings.local_embedding_base_url)
    path = settings.data_dir / STRUCTURE_FILE
    if not path.is_file():
        raise ConfigurationError(f"구조 청크 파일이 없습니다: {path}. 색인할 때 쓴 파일을 RFP_DATA_DIR의 {STRUCTURE_FILE}에 두세요.")
    rows, source_sha256 = read_structure(path)
    chunks = structure_documents(rows, settings.chunking.method)
    # 중복 공고(예: R075)의 doc_id로 검색해도 대표 공고(R006)의 chunk를 찾는다.
    aliases = document_aliases((row["doc_id"], row.get("duplicate_doc_ids", [])) for row in rows)
    spec = index_spec(settings, source_sha256, len(chunks))
    store = open_store(client, spec, embeddings)
    logger.info("검색 색인: %s (chunk %d개)", spec.name, spec.chunk_count)
    return ChromaRetriever(store, aliases)
