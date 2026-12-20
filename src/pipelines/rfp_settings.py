"""검색 CLI와 평가 실행기가 공유하는 베이스라인 설정."""

from src.config import DEFAULT_CONFIG_FILE, PROJECT_ROOT, load_config_file

EMBED_MODEL = "text-embedding-3-small"
STRUCTURE_PATH = PROJECT_ROOT / "data/processed/structure_chunks.jsonl"


def default_top_k() -> int:
    return load_config_file(PROJECT_ROOT / DEFAULT_CONFIG_FILE).retrieval.top_k
