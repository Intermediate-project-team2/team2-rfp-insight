"""서버와 평가가 쓰는 실제 검색기를 만든다. 이미 만든 Chroma 색인만 열고, 문서를 새로 임베딩하지 않는다."""

import logging

from pydantic import TypeAdapter, ValidationError

from src.chunking.embedding_input import read_structure
from src.config import Settings, require_chunk_file
from src.embeddings.openai_embeddings import create_embeddings
from src.retrieval.chroma_retriever import ChromaRetriever
from src.retrieval.contract import Span
from src.vectorstore.chroma import IndexSpec, open_store
from src.vectorstore.documents import document_aliases, structure_documents
# 색인 CLI(src/pipelines/rag/build_index.py)도 이 함수로 같은 색인 이름을 만든다.
from src.vectorstore.index import index_spec

logger = logging.getLogger(__name__)

__all__ = ["create_retriever", "index_spec", "open_index"]

_SPANS_BY_CHUNK_ID = TypeAdapter(dict[str, list[Span]])


def read_spans(rows: list[dict]) -> dict[str, list[Span]]:
    """청크 파일의 행에서 chunk_id → spans 표를 만든다. spans가 없는 청크는 빈 리스트다.

    형식이 틀리면 질문을 받았을 때가 아니라 서버가 시작할 때 멈춘다.
    """
    try:
        return _SPANS_BY_CHUNK_ID.validate_python({row["chunk_id"]: row.get("spans") or [] for row in rows})
    except ValidationError as error:
        chunk_id = error.errors()[0]["loc"][0]
        raise ValueError(f"청크 파일의 spans 형식이 틀렸습니다: {chunk_id}") from error


def create_retriever(settings: Settings, client) -> ChromaRetriever:
    """client는 Chroma 서버 연결(src/vectorstore/chroma.py의 create_client)이다. 닫는 것은 부른 쪽이 한다."""
    retriever, _ = open_index(settings, client)
    return retriever


def open_index(settings: Settings, client) -> tuple[ChromaRetriever, IndexSpec]:
    """create_retriever와 같고, 연 색인의 이름과 청크 파일 해시(IndexSpec)도 돌려준다. 평가 실행 기록에 남길 때 쓴다.

    색인 이름에 청크 파일의 해시와 청크 수가 들어가므로, 색인할 때 쓴 청크 파일을 읽어야 색인을 찾을 수 있다.
    청크 파일은 설정 파일의 [chunking] path가 정하고, 색인 CLI(src/pipelines/rag/build_index.py)도 같은 파일을 읽는다.
    색인에는 spans가 없으므로, 같은 청크 파일에서 읽어 검색 결과에 붙인다.
    색인이 없거나 맞지 않으면 IndexUnavailable, 필요한 설정이나 파일이 없으면 ConfigurationError다.
    """
    embeddings = create_embeddings(settings.embedding, settings.openai_api_key, settings.local_embedding_base_url)
    rows, source_sha256 = read_structure(require_chunk_file(settings))
    chunks = structure_documents(rows, settings.chunking.method)
    # 중복 공고(예: R075)의 doc_id로 검색해도 대표 공고(R006)의 chunk를 찾는다.
    aliases = document_aliases((row["doc_id"], row.get("duplicate_doc_ids", [])) for row in rows)
    spans = read_spans(rows)
    spec = index_spec(settings, source_sha256, len(chunks))
    store = open_store(client, spec, embeddings)
    logger.info("검색 색인: %s (chunk %d개)", spec.name, spec.chunk_count)
    return ChromaRetriever(store, aliases, spans), spec
