"""Chroma 서버 연결과 구조 청크 색인의 생성·검증. 서버는 open_store로 이미 만든 색인만 열고, 색인은 CLI(index_documents)가 만든다."""

import hashlib
from dataclasses import dataclass

import chromadb
from chromadb.errors import NotFoundError
from langchain_chroma import Chroma


class IndexUnavailable(RuntimeError):
    """서버에 연결할 수 없거나 검증된 색인이 없는 경우."""


def create_client(host: str, port: int):
    try:
        client = chromadb.HttpClient(host=host, port=port)
        client.heartbeat()
        return client
    except Exception as exc:
        raise IndexUnavailable("Chroma 연결 실패. 서버 상태와 RFP_CHROMA_HOST/PORT를 확인하세요.") from exc


@dataclass(frozen=True)
class IndexSpec:
    prefix: str
    model: str
    source_sha256: str
    chunk_count: int
    provider: str
    chunk_method: str

    @property
    def name(self) -> str:
        model_id = hashlib.sha256(self.model.encode()).hexdigest()[:16]
        return f"{self.prefix}-{self.provider}-{model_id}-{self.source_sha256[:24]}"

    @property
    def metadata(self) -> dict:
        return dict(embedding_model=self.model, provider=self.provider,
                    source_sha256=self.source_sha256, chunk_count=self.chunk_count,
                    chunk_method=self.chunk_method, distance="cosine")


def _store(client, spec, embeddings):
    return Chroma(client=client, collection_name=spec.name, embedding_function=embeddings,
                  create_collection_if_not_exists=False)


def _verify_contents(collection, spec):
    count = collection.count()
    if count != spec.chunk_count or count == 0:
        raise IndexUnavailable(f"Chroma 색인 개수 불일치: 입력 {spec.chunk_count}, 저장 {count}")
    if collection.configuration_json["hnsw"]["space"] != "cosine":
        raise IndexUnavailable("코사인 거리 색인이 아닙니다.")
    return len(collection.get(limit=1, include=["embeddings"])["embeddings"][0])


def _verify_ready(collection, spec):
    meta = collection.metadata or {}
    if meta.get("index_status") != "ready":
        raise IndexUnavailable("색인이 완료되지 않았습니다. 진행 중인 작업을 확인하세요.")
    if any(meta.get(k) != v for k, v in spec.metadata.items()):
        raise IndexUnavailable("색인 데이터 또는 모델 설정이 일치하지 않습니다.")
    if meta.get("embedding_dimension") != _verify_contents(collection, spec):
        raise IndexUnavailable("저장된 임베딩 차원이 색인 정보와 다릅니다.")


def open_store(client, spec: IndexSpec, embeddings) -> Chroma:
    """기존 색인만 연다. 누락된 컬렉션을 만들거나 문서를 임베딩하지 않는다."""
    try:
        collection = client.get_collection(spec.name)
    except NotFoundError:
        raise IndexUnavailable(
            f"색인 없음: {spec.name}. 같은 옵션으로 python -m src.pipelines.rag.build_index 를 실행하세요."
        ) from None
    _verify_ready(collection, spec)
    return _store(client, spec, embeddings)


def index_documents(client, spec: IndexSpec, chunks, embeddings) -> bool:
    """새로 색인했으면 True, 완성된 동일 색인을 재사용하면 False."""
    if not chunks or len(chunks) != spec.chunk_count:
        raise ValueError("입력 청크 수가 색인 설정과 다릅니다.")
    try:
        collection = client.get_collection(spec.name)
    except NotFoundError:
        # 동시 실행 시 create_collection에 성공한 한 프로세스만 임베딩한다.
        collection = client.create_collection(
            name=spec.name, embedding_function=None,
            metadata={**spec.metadata, "index_status": "building"},
            configuration={"hnsw": {"space": "cosine"}},
        )
    else:
        _verify_ready(collection, spec)
        return False

    store = _store(client, spec, embeddings)
    for start in range(0, len(chunks), 256):
        store.add_documents(chunks[start:start + 256])
    dimension = _verify_contents(collection, spec)
    collection.modify(metadata={**spec.metadata, "index_status": "ready",
                                "embedding_dimension": dimension})
    return True
