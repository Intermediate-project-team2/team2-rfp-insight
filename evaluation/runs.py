"""실험 결과 폴더의 위치. 실험설정 하나 = `{RFP_DATA_DIR}/runs/{실험 이름}/` 폴더 하나.

    runs/{실험 이름}/
    ├── setting.toml    실험설정 파일 사본 (검색 평가, 생성 베이스라인, 에이전트 평가 중 처음 실행한 것이 복사)
    ├── retrieval/      검색 평가 결과
    ├── generation/     생성 베이스라인의 답변과 채점 결과
    └── agent/          에이전트의 답변, 채점 결과, 도구 호출·검색 기록

실험 이름은 실험설정 파일 이름과 같다(configs/02-top-k-9.toml → 02-top-k-9).
이름 규칙은 docs/experiment-naming.md에 있다. 경로는 여기서만 만든다.
"""

import hashlib
import re
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from src.config import Settings
from src.retrieval import bm25
from src.retrieval.combine import RRF_CONSTANT

# 영어 소문자, 숫자, 하이픈만. "../" 같은 이름으로 runs/ 밖을 가리키는 것도 막는다
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
SETTING_FILE = "setting.toml"
# 답변을 만들어 채점하는 대상 = 실험 폴더 안의 폴더 이름. 채점기(evaluation.generation)의 --target 값이다
GENERATION = "generation"
AGENT = "agent"
ANSWER_TARGETS = (GENERATION, AGENT)
# 흐름만 확인하는 실행(demo 임베딩 검색 평가, 생성 베이스라인 --limit)은 실험 폴더 대신 여기에 쓴다. 이름 규칙에 없는 _로 시작해 실험 이름과 겹치지 않는다
DEMO_DIR = "_demo"


def runs_root(data_dir: Path) -> Path:
    """모든 실험 폴더가 들어 있는 곳."""
    return data_dir / "runs"


def check_name(name: str) -> str:
    if not NAME_PATTERN.fullmatch(name):
        raise ValueError(f"실험 이름은 영어 소문자, 숫자, 하이픈만 씁니다(docs/experiment-naming.md): {name!r}")
    return name


def experiment_dir(data_dir: Path, name: str) -> Path:
    return runs_root(data_dir) / check_name(name)


def demo_dir(data_dir: Path, name: str, now: datetime | None = None) -> Path:
    """흐름 확인용 실행의 결과 폴더. 같은 설정으로 여러 번 돌려도 겹치지 않게 시각을 붙인다."""
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%S-%f")
    return runs_root(data_dir) / DEMO_DIR / f"{check_name(name)}-{stamp}"


def parent_child_record(settings: Settings) -> dict | None:
    """run_info.json의 retrieval.parent_child. 검색 결과의 chunk_id가 어느 parent 파일의 것인지 남긴다. 쓰지 않으면 None이다.

    생성 베이스라인과 에이전트 평가가 같은 형식으로 적는다. child 파일의 해시는 색인 이름과 함께 따로 남는다.
    """
    if settings.parent_child is None:
        return None
    return {
        "parent_path": settings.parent_child.parent_path,
        "parent_sha256": hashlib.sha256(settings.parent_chunk_file.read_bytes()).hexdigest(),
        "candidate_k": settings.parent_child.candidate_k,
    }


def reranking_record(settings: Settings) -> dict | None:
    """모델·정밀도·요청 장치·의존성 버전을 기록한다. 실제 선택 장치는 검색기 시작 로그에도 남긴다."""
    if settings.reranking is None:
        return None
    return {
        **settings.reranking.model_dump(),
        "input_policy": "body-only-v2", "pad_to_multiple_of": 32,
        "score_semantics": "raw_cross_encoder_logit",
        "packages": {name: version(name) for name in ("torch", "transformers")},
    }


def hybrid_record(settings: Settings) -> dict | None:
    """run_info.json에 남기는 하이브리드 검색 설정. 쓰지 않았으면 None이다. 설정 파일에 없는 BM25와 RRF의 상수도 함께 남긴다."""
    if settings.hybrid is None:
        return None
    return {
        **settings.hybrid.model_dump(),
        "candidate_k": settings.parent_child.candidate_k,
        "bm25": {"k1": bm25.K1, "b": bm25.B, "pieces": "한글 2글자, 영문·숫자는 통째", "text": "머리말 + 본문"},
        "rrf_constant": RRF_CONSTANT,
    }


def keep_setting(config_file: Path, folder: Path) -> None:
    """실험설정 파일을 실험 폴더에 복사해 둔다. 이미 사본이 있으면 지금 설정과 같은지 확인한다.

    결과가 나온 뒤 설정 파일을 고치면 같은 이름 아래 다른 설정의 결과가 섞이므로 멈춘다.
    """
    content = config_file.read_bytes()
    copy = folder / SETTING_FILE
    if copy.exists():
        if copy.read_bytes() != content:
            raise ValueError(
                f"{config_file.name}의 내용이 이 실험의 {SETTING_FILE}과 다릅니다. "
                "결과가 나온 뒤에는 설정을 고치지 말고 새 번호로 실험설정 파일을 만드세요.")
        return
    folder.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(content)
