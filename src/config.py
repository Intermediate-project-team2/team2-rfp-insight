"""Local configuration without provider selection or credential output."""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Annotated, Literal, Self

from dotenv import dotenv_values
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, StringConstraints, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
DEFAULT_CONFIG_FILE = "configs/01-baseline.toml"
DEFAULT_MAX_QUESTION_LENGTH = 4000


class ConfigurationError(ValueError):
    """A configuration error safe to display without its supplied value."""


def _inside_data_dir(value: str) -> str:
    # message에 값을 넣지 않는다(load_config_file).
    if not value.strip():
        raise ValueError("비어 있음")
    if "\\" in value:
        raise ValueError("폴더 구분은 /로 적음")
    if PurePosixPath(value).is_absolute() or PureWindowsPath(value).drive:
        raise ValueError("RFP_DATA_DIR 기준 상대경로로 적음(맨 앞에 /를 붙이지 않음)")
    if ".." in PurePosixPath(value).parts:
        raise ValueError("RFP_DATA_DIR 밖을 가리킬 수 없음(..)")
    return value


# RFP_DATA_DIR 기준 상대경로. PC와 컨테이너가 같은 설정을 쓰게 한다.
DataPath = Annotated[str, Field(strict=True), AfterValidator(_inside_data_dir)]


class _FileSection(BaseModel):
    # 모르는 key는 오타로 보고 거부한다. 읽은 뒤에는 바꿀 수 없다.
    model_config = ConfigDict(extra="forbid", frozen=True)


class RetrievalConfig(_FileSection):
    # strict: "4", 4.0, true를 정수로 바꾸지 않는다.
    top_k: int = Field(ge=1, le=20, strict=True)
    metadata_similarity_threshold: float = Field(ge=0, le=1, strict=True)


class EmbeddingConfig(_FileSection):
    provider: Literal["openai", "local"]
    model: str = Field(pattern=r"\S")


class ChunkingConfig(_FileSection):
    # 청크 파일의 각 행 method 값. 색인과 평가는 이 값의 청크만 받는다.
    method: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$")
    # 색인, 서버, 평가가 읽는 청크 파일
    path: DataPath


class VectorStoreConfig(_FileSection):
    collection_name: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}$")


class LLMConfig(_FileSection):
    provider: Literal["openai", "local"]
    model: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1),
    ]
    timeout_seconds: int = Field(ge=1, strict=True)
    max_retries: int = Field(ge=0, strict=True)


class DocumentSearchConfig(_FileSection):
    # 조건으로 공고를 찾을 때, 기관명이나 사업명이 이 값 이상 비슷한 공고만 후보로 본다. 0.0~1.0
    min_name_similarity: float = Field(ge=0, le=1, strict=True)


class GenerationConfig(_FileSection):
    """답변 생성 기법의 스위치. 답변 생성 평가(evaluation/generation/baseline.py)만 쓴다.

    서버와 검색 평가도 같은 파일을 읽지만 이 값은 쓰지 않는다.
    다른 칸과 달리 적지 않아도 되고, 적지 않으면 모두 꺼진 것으로 본다. 결과가 나온 실험설정 파일은 고칠 수 없어서
    (evaluation/runs.py의 keep_setting), 필수로 하면 예전 설정 파일을 모두 읽을 수 없게 된다.
    """

    # strict: 1이나 "true"를 켜짐으로 바꾸지 않는다.
    # 앞 대화를 보고 질문을 다시 써서 검색하고, 앞 대화를 답변 생성에도 넣는다.
    history: bool = Field(default=False, strict=True)


class ParentChildConfig(_FileSection):
    """parent-child 검색. 작은 child 청크로 찾고, 그 child가 속한 큰 parent 청크를 돌려준다(docs/retrieval/retrieval.md).

    child는 [chunking] path의 청크 파일이고 색인도 child만 만든다. parent는 색인하지 않고 파일에서 읽는다.
    """

    # child의 parent_chunk_id가 가리키는 청크 파일
    parent_path: DataPath
    # 질문마다 찾을 child 수. 같은 parent의 child는 하나로 합치므로 top_k보다 넉넉하게 정한다
    candidate_k: int = Field(ge=1, le=100, strict=True)


class RerankingConfig(_FileSection):
    """58번 CE Parent 실험의 본문 전용 로컬 모델. 생략하면 기존 검색을 유지한다."""

    model: Literal["BAAI/bge-reranker-v2-m3"] = "BAAI/bge-reranker-v2-m3"
    revision: Literal["953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"] = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
    target: Literal["parent"] = "parent"
    max_length: int = Field(default=8192, ge=32, le=8192, multiple_of=32, strict=True)
    batch_size: int = Field(default=2, ge=1, strict=True)
    device: Literal["auto", "cpu", "cuda", "mps"] = "auto"
    precision: Literal["float16", "float32"] = "float16"
    local_files_only: bool = Field(default=True, strict=True)


class HybridConfig(_FileSection):
    """벡터 검색과 BM25(낱말 검색)를 함께 쓰는 검색(docs/retrieval/retrieval.md). 적지 않으면 벡터 검색만 쓴다.

    두 검색이 child를 [parent_child] candidate_k개씩 찾고, 합쳐서 parent를 [retrieval] top_k개 돌려준다.
    top_k는 두 검색을 합친 전체 수다. 벡터 검색의 몫은 top_k - n_bm25다.
    [reranking]과 함께 쓰면 합친 parent n_parents개를 CE가 다시 줄 세워 top_k개를 돌려준다. 이때 전체 수는 n_parents다.
    """

    # "vector_first": 벡터 검색의 parent를 앞에 두고 BM25의 parent를 뒤에 붙인다. "bm25_first": 그 반대다.
    # "rrf": 두 검색의 child 순위를 섞어(Reciprocal Rank Fusion) 앞에서부터 고른다.
    method: Literal["vector_first", "bm25_first", "rrf"]
    # parent 중 BM25의 몫. "rrf"는 몫을 나누지 않으므로 적지 않는다
    n_bm25: int | None = Field(default=None, ge=1, strict=True)
    # [reranking]과 함께 쓸 때만 적는다. CE에 넘길 parent 수(두 검색을 합친 수)
    n_parents: int | None = Field(default=None, ge=1, strict=True)

    @model_validator(mode="after")
    def _share_only_when_appending(self) -> Self:
        if self.method == "rrf" and self.n_bm25 is not None:
            raise ValueError("hybrid.method가 rrf이면 n_bm25를 적지 않음")
        if self.method != "rrf" and self.n_bm25 is None:
            raise ValueError(f"hybrid.method가 {self.method}이면 n_bm25가 필요함")
        return self


class FileConfig(_FileSection):
    """configs/의 설정 파일 하나. generation, parent_child, reranking, hybrid 외의 섹션은 필수다."""

    retrieval: RetrievalConfig
    embedding: EmbeddingConfig
    chunking: ChunkingConfig
    vectorstore: VectorStoreConfig
    llm: LLMConfig
    document_search: DocumentSearchConfig
    generation: GenerationConfig = GenerationConfig()
    # 적지 않으면 찾은 청크를 그대로 돌려주는 검색을 쓴다. 예전 설정 파일을 읽을 수 있도록 필수로 두지 않는다.
    parent_child: ParentChildConfig | None = None
    reranking: RerankingConfig | None = None
    hybrid: HybridConfig | None = None

    @model_validator(mode="after")
    def _enough_child_candidates(self) -> Self:
        if self.reranking is not None and self.parent_child is None:
            raise ValueError("reranking은 parent_child 설정이 필요함")
        if self.hybrid is not None:
            if self.parent_child is None:
                raise ValueError("hybrid는 parent_child 설정이 필요함")
            n_bm25, n_parents = self.hybrid.n_bm25, self.hybrid.n_parents
            if self.reranking is None:
                if n_parents is not None:
                    raise ValueError("hybrid.n_parents는 reranking과 함께 쓸 때만 적음(reranking이 없으면 retrieval.top_k가 합친 수)")
                # top_k가 n_bm25 이하이면 벡터 검색의 몫이 없다
                if n_bm25 is not None and self.retrieval.top_k <= n_bm25:
                    raise ValueError("retrieval.top_k는 hybrid.n_bm25보다 커야 함(top_k는 벡터 검색과 BM25를 합친 수)")
            else:
                if n_parents is None:
                    raise ValueError("hybrid와 reranking을 함께 쓰면 hybrid.n_parents가 필요함(CE에 넘길 parent 수)")
                if n_parents < self.retrieval.top_k:
                    raise ValueError("hybrid.n_parents는 retrieval.top_k 이상이어야 함(CE가 n_parents개를 줄 세워 top_k개를 돌려줌)")
                if n_bm25 is not None and n_parents <= n_bm25:
                    raise ValueError("hybrid.n_parents는 hybrid.n_bm25보다 커야 함(n_parents는 벡터 검색과 BM25를 합친 수)")
        if self.parent_child is not None and self.parent_child.candidate_k < self.retrieval.top_k:
            raise ValueError("parent_child.candidate_k는 retrieval.top_k 이상이어야 함")
        return self


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str
    config_file: Path
    retrieval: RetrievalConfig
    embedding: EmbeddingConfig
    chunking: ChunkingConfig
    vectorstore: VectorStoreConfig
    chroma_host: str | None
    chroma_port: int
    llm: LLMConfig
    document_search: DocumentSearchConfig
    # 질문 한 건의 최대 글자 수. 모델의 입력 한도에 맞춰 조절한다(docs/API.md 6번).
    max_question_length: int
    # 서버를 켤 때만 필요하다. password가 들어 있으므로 repr에서 숨긴다.
    database_url: str | None = field(default=None, repr=False)
    # repr=False: 화면에 출력해도 key가 보이지 않는다.
    openai_api_key: str | None = field(default=None, repr=False)
    local_llm_base_url: str | None = None
    local_embedding_base_url: str | None = None
    # session cookie의 서명 key. 서버를 켤 때만 필요하다.
    session_secret: str | None = field(default=None, repr=False)
    # 답변 생성 평가에서만 쓰는 기법 스위치
    generation: GenerationConfig = GenerationConfig()
    # None이면 parent-child 검색을 쓰지 않는다
    parent_child: ParentChildConfig | None = None
    reranking: RerankingConfig | None = None
    # None이면 BM25를 쓰지 않는다
    hybrid: HybridConfig | None = None

    @property
    def chunk_file(self) -> Path:
        """설정 파일의 [chunking] path가 가리키는 청크 파일. 경로는 여기서만 만든다."""
        return self.data_dir / self.chunking.path

    @property
    def parent_chunk_file(self) -> Path | None:
        """설정 파일의 [parent_child] parent_path가 가리키는 청크 파일. parent-child 검색을 쓰지 않으면 None이다."""
        return self.data_dir / self.parent_child.parent_path if self.parent_child is not None else None


def _describe(error: dict) -> str:
    location = ".".join(str(part) for part in error["loc"])
    if error["type"] == "missing":
        return f"{location}: 항목이 없음"
    if error["type"] == "extra_forbidden":
        return f"{location}: 알 수 없는 항목"
    # 여러 항목을 함께 보는 검사(FileConfig)는 위치가 없고 문구에 항목 이름이 있다.
    return f"{location}: {error['msg']}" if location else error["msg"]


def load_config_file(path: Path) -> FileConfig:
    """configs/의 TOML 파일을 읽고 검증한다. 값은 message에 넣지 않는다."""
    try:
        with path.open("rb") as file:
            raw = tomllib.load(file)
    except FileNotFoundError:
        raise ConfigurationError(f"설정 파일이 없습니다: {path.name} (RFP_CONFIG_FILE 확인)") from None
    except tomllib.TOMLDecodeError:
        raise ConfigurationError(f"설정 파일({path.name})의 TOML 형식이 잘못되었습니다.") from None
    except (OSError, UnicodeError):
        raise ConfigurationError(f"설정 파일({path.name})을 읽을 수 없습니다.") from None
    try:
        return FileConfig.model_validate(raw)
    except ValidationError as error:
        details = ", ".join(_describe(item) for item in error.errors())
        raise ConfigurationError(f"설정 파일({path.name})을 확인하세요: {details}") from None


def require_chunk_file(settings: Settings) -> Path:
    """설정 파일의 [chunking] path가 가리키는 청크 파일. 없으면 찾은 경로와 고칠 곳을 알려 준다.

    색인 CLI, 검색 확인, 서버, 생성 평가가 같은 문구를 쓴다.
    """
    path = settings.chunk_file
    if not path.is_file():
        raise ConfigurationError(
            f"구조 청크 파일이 없습니다: {path}. "
            f"설정 파일({settings.config_file.name})의 [chunking] path는 RFP_DATA_DIR 기준 경로입니다. 그 위치에 파일을 두세요.")
    return path


def require_parent_chunk_file(settings: Settings) -> Path:
    """설정 파일의 [parent_child] parent_path가 가리키는 청크 파일. [parent_child]가 있을 때만 부른다."""
    path = settings.parent_chunk_file
    if not path.is_file():
        raise ConfigurationError(
            f"parent 청크 파일이 없습니다: {path}. "
            f"설정 파일({settings.config_file.name})의 [parent_child] parent_path는 RFP_DATA_DIR 기준 경로입니다. "
            "그 위치에 파일을 두세요.")
    return path


def load_override_file(env_file: Path | None = None) -> Path | None:
    """청킹의 표 경계 판정 파일 지정(RFP_OVERRIDE_FILE). 서버 설정과 무관하게 이 값만 읽는다. 상대경로는 저장소 루트 기준."""
    path = env_file if env_file is not None else PROJECT_ROOT / ".env"
    try:
        values = dotenv_values(path, interpolate=False) if path.is_file() else {}
    except (OSError, UnicodeError):
        raise ConfigurationError("환경변수 파일을 읽을 수 없습니다.") from None
    value = (os.environ.get("RFP_OVERRIDE_FILE", values.get("RFP_OVERRIDE_FILE")) or "").strip()
    return PROJECT_ROOT / value if value else None


def load_settings(env_file: Path | None = None) -> Settings:
    """Read .env without changing os.environ; environment variables take priority."""
    path = env_file if env_file is not None else PROJECT_ROOT / ".env"
    if env_file is not None and not path.is_file():
        raise ConfigurationError("지정한 환경변수 파일이 없습니다.")
    try:
        values = dotenv_values(path, interpolate=False) if path.is_file() else {}
    except (OSError, UnicodeError):
        raise ConfigurationError("환경변수 파일을 읽을 수 없습니다.") from None

    def read(name: str, default: str) -> str:
        value = os.environ.get(name, values.get(name, default))
        if value is None or not value.strip():
            raise ConfigurationError(f"{name} 값이 비어 있습니다.")
        return value.strip()

    level = read("RFP_LOG_LEVEL", "INFO").upper()
    if level not in LOG_LEVELS:
        raise ConfigurationError("RFP_LOG_LEVEL은 DEBUG/INFO/WARNING/ERROR/CRITICAL 중 하나여야 합니다.")
    data_dir = Path(read("RFP_DATA_DIR", "data"))
    if not data_dir.is_absolute():
        data_dir = PROJECT_ROOT / data_dir
    config_file = Path(read("RFP_CONFIG_FILE", DEFAULT_CONFIG_FILE))
    if not config_file.is_absolute():
        config_file = PROJECT_ROOT / config_file
    file_config = load_config_file(config_file)

    def read_or_none(name: str) -> str | None:
        # 비어 있어도 여기서는 오류로 보지 않는다. LLM과 임베딩을 만들 때 create_llm, create_embeddings가 확인한다.
        return (os.environ.get(name) or values.get(name) or "").strip() or None

    raw_length = read("RFP_MAX_QUESTION_LENGTH", str(DEFAULT_MAX_QUESTION_LENGTH))
    if not (raw_length.isascii() and raw_length.isdigit() and int(raw_length) >= 1):
        raise ConfigurationError("RFP_MAX_QUESTION_LENGTH는 1 이상의 정수여야 합니다.")

    def read_optional(name: str) -> str | None:
        return read(name, "") if name in os.environ or name in values else None

    port = read("RFP_CHROMA_PORT", "8000")
    if not port.isascii() or not port.isdigit() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise ConfigurationError("RFP_CHROMA_PORT는 1~65535 사이의 정수여야 합니다.")
    database_url = read_optional("RFP_DATABASE_URL")
    session_secret = read_optional("RFP_SESSION_SECRET")
    return Settings(
        data_dir=data_dir,
        log_level=level,
        config_file=config_file,
        retrieval=file_config.retrieval,
        embedding=file_config.embedding,
        chunking=file_config.chunking,
        vectorstore=file_config.vectorstore,
        chroma_host=read_optional("RFP_CHROMA_HOST"),
        chroma_port=int(port),
        llm=file_config.llm,
        document_search=file_config.document_search,
        generation=file_config.generation,
        parent_child=file_config.parent_child,
        reranking=file_config.reranking,
        hybrid=file_config.hybrid,
        openai_api_key=read_or_none("OPENAI_API_KEY"),
        local_llm_base_url=read_or_none("RFP_LOCAL_LLM_BASE_URL"),
        local_embedding_base_url=read_or_none("RFP_LOCAL_EMBEDDING_BASE_URL"),
        max_question_length=int(raw_length),
        database_url=database_url,
        session_secret=session_secret,
    )
