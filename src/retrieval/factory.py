"""서버와 평가가 쓰는 실제 검색기를 만든다. 이미 만든 Chroma 색인만 열고, 문서를 새로 임베딩하지 않는다."""

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from pydantic import TypeAdapter, ValidationError

from src.chunking.embedding_input import read_structure
from src.config import ConfigurationError, Settings, require_chunk_file, require_parent_chunk_file
from src.embeddings.openai_embeddings import create_embeddings
from src.retrieval.bm25 import BM25
from src.retrieval.chroma_retriever import ChromaRetriever, ParentChildRetriever, to_retrieved_chunk
from src.retrieval.contract import RetrievedChunk, Retriever, Span
from src.retrieval.hybrid import HybridRetriever
from src.vectorstore.chroma import IndexSpec, open_store
from src.vectorstore.documents import document_aliases, structure_body, structure_documents
# 색인 CLI(src/pipelines/rag/build_index.py)도 이 함수로 같은 색인 이름을 만든다.
from src.vectorstore.index import index_spec

if TYPE_CHECKING:
    from langchain_chroma import Chroma

logger = logging.getLogger(__name__)

__all__ = ["create_retriever", "index_spec", "open_index", "retriever_builder"]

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


def read_parents(settings: Settings, child_rows: list[dict]) -> dict[str, RetrievedChunk]:
    """[parent_child] parent_path의 청크 파일을 읽어 child의 chunk_id → parent 표를 만든다. parent는 색인하지 않는다.

    파일의 형식이 틀렸거나 child 파일과 짝이 맞지 않으면 ConfigurationError다. chunk_id는 문서 안의 순번이라서 다른 방법으로
    나눈 청크 파일에도 같은 ID가 있다. 그래서 ID뿐 아니라 child의 본문이 parent 본문 안에 있는지도 본다.
    [chunking] method는 색인하는 child의 값이라 parent와는 대조하지 않는다.
    """
    path = require_parent_chunk_file(settings)
    try:
        rows, _ = read_structure(path)
        spans = read_spans(rows)
        parents = {
            document.id: to_retrieved_chunk(document, 0, spans[document.id])
            for document in structure_documents(rows, method=None)
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ConfigurationError(
            f"parent 청크 파일의 형식이 틀렸습니다: {path}. "
            f"설정 파일({settings.config_file.name})의 [parent_child] parent_path를 확인하세요. 이유: {error}") from error
    parent_of = {}
    for row in child_rows:
        parent = parents.get(row.get("parent_chunk_id"))
        if parent is None or parent.doc_id != row["doc_id"] or structure_body(row["text"]) not in parent.text:
            raise ConfigurationError(
                f"설정 파일({settings.config_file.name})의 [chunking] path와 [parent_child] parent_path가 짝이 맞지 않습니다: "
                f"child {row['chunk_id']}의 parent가 {path.parent.name}/{path.name}에 없거나 내용이 다릅니다.")
        parent_of[row["chunk_id"]] = parent
    logger.info("parent-child 검색: parent %d개, 질문마다 child %d개를 찾음", len(parents), settings.parent_child.candidate_k)
    return parent_of


def retriever_builder(settings: Settings, rows: list[dict]) -> Callable[["Chroma"], Retriever]:
    """연 색인(store)을 넣으면 설정에 맞는 검색기를 만드는 함수를 돌려준다. rows는 [chunking] path의 청크 파일이다.

    [parent_child]가 있으면 ParentChildRetriever, [reranking]도 있으면 CE Parent 검색기, [hybrid]도 있으면 HybridRetriever다.
    [hybrid]와 [reranking]이 함께 있으면 HybridRetriever가 고른 parent를 CE가 다시 줄 세운다(ParentPoolRerankingRetriever).
    모두 없으면 ChromaRetriever다. 서버, 검색 확인, 평가가 모두 이 함수로 고른다.
    청크 파일은 여기서 다 읽고 검사하므로, 색인을 열기 전에 부르면 파일이 잘못됐을 때 먼저 알 수 있다.
    """
    # 중복 공고(예: R075)의 doc_id로 검색해도 대표 공고(R006)의 chunk를 찾는다.
    aliases = document_aliases((row["doc_id"], row.get("duplicate_doc_ids", [])) for row in rows)
    if settings.parent_child is None:
        if settings.reranking is not None:
            raise ConfigurationError("reranking은 parent_child 설정이 필요합니다.")
        if settings.hybrid is not None:
            raise ConfigurationError(
                f"하이브리드 검색에는 설정 파일({settings.config_file.name})의 [parent_child]가 필요합니다.")
        spans = read_spans(rows)
        return lambda store: ChromaRetriever(store, aliases, spans)
    parent_of = read_parents(settings, rows)
    candidate_k = settings.parent_child.candidate_k
    hybrid = settings.hybrid
    # CE 모델을 올리기 전에 확인한다
    if hybrid is not None and (settings.reranking is None) != (hybrid.n_parents is None):
        raise ConfigurationError("[hybrid] n_parents는 [reranking]과 함께 쓸 때만, 그리고 그때는 꼭 적습니다.")
    scorer = None
    if settings.reranking is not None:
        from src.retrieval.bge_reranker import BgeCrossEncoder

        scorer = BgeCrossEncoder(settings.reranking, settings.data_dir / "models")
        logger.info("CE Parent 검색: %s", scorer.identity)
    if hybrid is not None:
        # BM25도 벡터 색인처럼 머리말(기관명, 사업명)까지 넣어 찾는다. child 전체를 여기서 한 번 세어 둔다.
        bm25 = BM25({row["chunk_id"]: row["text"] for row in rows})
        logger.info("하이브리드 검색: method=%s, n_bm25=%s, BM25가 센 child %d개", hybrid.method, hybrid.n_bm25, len(rows))
        # "rrf"는 n_bm25를 쓰지 않는다
        def build_hybrid(store) -> HybridRetriever:
            return HybridRetriever(
                ChromaRetriever(store, aliases), bm25, parent_of, candidate_k, hybrid.n_bm25 or 0, hybrid.method, aliases)

        if scorer is None:
            return build_hybrid
        from src.retrieval.parent_reranker import ParentPoolRerankingRetriever

        # HybridRetriever가 고른 parent n_parents개를 CE가 다시 줄 세운다. 검색을 부르는 쪽의 top_k는 CE 뒤에 남길 수다.
        logger.info("하이브리드 검색 뒤 CE 재정렬: parent 최대 %d개를 줄 세움", hybrid.n_parents)
        return lambda store: ParentPoolRerankingRetriever(build_hybrid(store), scorer, hybrid.n_parents)
    if scorer is not None:
        from src.retrieval.parent_reranker import ParentRerankingRetriever

        return lambda store: ParentRerankingRetriever(ChromaRetriever(store, aliases), parent_of, scorer, candidate_k)
    return lambda store: ParentChildRetriever(ChromaRetriever(store, aliases), parent_of, candidate_k)


def create_retriever(settings: Settings, client) -> Retriever:
    """client는 Chroma 서버 연결(src/vectorstore/chroma.py의 create_client)이다. 닫는 것은 부른 쪽이 한다."""
    retriever, _ = open_index(settings, client)
    return retriever


def open_index(settings: Settings, client) -> tuple[Retriever, IndexSpec]:
    """create_retriever와 같고, 연 색인의 이름과 청크 파일 해시(IndexSpec)도 돌려준다. 평가 실행 기록에 남길 때 쓴다.

    색인 이름에 청크 파일의 해시와 청크 수가 들어가므로, 색인할 때 쓴 청크 파일을 읽어야 색인을 찾을 수 있다.
    청크 파일은 설정 파일의 [chunking] path가 정하고, 색인 CLI(src/pipelines/rag/build_index.py)도 같은 파일을 읽는다.
    색인에는 spans가 없으므로, 같은 청크 파일에서 읽어 검색 결과에 붙인다. parent-child 검색이면 parent 청크 파일에서 읽는다.
    색인이 없거나 맞지 않으면 IndexUnavailable, 필요한 설정이나 파일이 없으면 ConfigurationError다.
    """
    embeddings = create_embeddings(settings.embedding, settings.openai_api_key, settings.local_embedding_base_url)
    rows, source_sha256 = read_structure(require_chunk_file(settings))
    chunks = structure_documents(rows, settings.chunking.method)
    build = retriever_builder(settings, rows)
    spec = index_spec(settings, source_sha256, len(chunks))
    store = open_store(client, spec, embeddings)
    logger.info("검색 색인: %s (chunk %d개)", spec.name, spec.chunk_count)
    return build(store), spec
