"""채점 모델 설정 파일(configs/generation_judge.json) 읽기.

채점 모델, 추론 단계, 토큰 상한, 예산, 단가처럼 자주 바꿀 수 있는 값을 코드 대신 이 파일에 둔다.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from src.config import PROJECT_ROOT

from .files import not_utf8_message
from .schema import EvalInputError

DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "generation_judge.json"

# 설정 파일에 꼭 있어야 하는 필드
CONFIG_FIELDS = (
    "judge_model", "reasoning_effort", "temperature", "max_output_tokens", "max_input_tokens",
    "default_budget_usd", "v1_pass_margin", "prices_per_1m_tokens", "prices_checked_at", "prices_source",
)


@dataclass(frozen=True)
class Price:
    """100만 토큰당 달러."""

    input: float
    output: float


@dataclass(frozen=True)
class JudgeConfig:
    """채점 모델 설정. 필드 뜻은 설계 5-9를 본다."""

    judge_model: str              # 채점 모델 이름
    reasoning_effort: str         # 채점 모델의 추론 단계. 높을수록 비싸고 느리다
    temperature: float | None     # None이면 보내지 않는다(모델 기본값)
    max_output_tokens: int        # 채점 모델 응답의 최대 길이. 예상 비용은 이 값으로 계산(최대치)
    max_input_tokens: int         # 이보다 긴 프롬프트는 보내지 않고 "채점 못 함"으로 둔다
    default_budget_usd: float     # 실행 1번의 비용 상한 기본값
    v1_pass_margin: int           # V1 판정에서 최고 기록보다 몇 개까지 적어도 통과인지
    prices: dict[str, Price | None]  # 모델별 단가. 모르면 None
    prices_checked_at: str | None    # 단가를 공식 가격표로 확인한 날짜. 없으면 "단가 미확인"
    prices_source: str               # 단가를 어디서 가져왔는지

    @property
    def judge_price(self) -> Price | None:
        """채점 모델의 단가."""
        return self.price_for(self.judge_model)

    def price_for(self, model: str | None) -> Price | None:
        """모델의 단가. 단가표에 없는 모델(예: 로컬 모델)이면 None."""
        if model is None:
            return None
        return self.prices.get(model)


def _parse_price(value) -> Price | None:
    """{"input": 1.0, "output": 5.0} → Price. 둘 중 하나라도 null이면 단가를 모르는 것으로 본다."""
    if not isinstance(value, dict) or value.get("input") is None or value.get("output") is None:
        return None
    return Price(input=float(value["input"]), output=float(value["output"]))


def load_judge_config(path: Path = DEFAULT_CONFIG_PATH) -> JudgeConfig:
    """설정 파일을 읽는다. 필드가 빠졌으면 어느 필드인지 알려 준다."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError:
        raise EvalInputError(f"설정 파일을 읽을 수 없습니다: {path.name}") from None
    except UnicodeDecodeError:
        raise EvalInputError(not_utf8_message(path)) from None
    except json.JSONDecodeError:
        raise EvalInputError(f"설정 파일의 JSON 형식이 잘못되었습니다: {path.name}") from None
    if not isinstance(raw, dict):
        raise EvalInputError(f"설정 파일은 JSON 객체여야 합니다: {path.name}")
    for name in CONFIG_FIELDS:
        if name not in raw:
            raise EvalInputError(f"{path.name}: '{name}' 필드가 없습니다")
    return JudgeConfig(
        judge_model=raw["judge_model"],
        reasoning_effort=raw["reasoning_effort"],
        temperature=raw["temperature"],
        max_output_tokens=raw["max_output_tokens"],
        max_input_tokens=raw["max_input_tokens"],
        default_budget_usd=raw["default_budget_usd"],
        v1_pass_margin=raw["v1_pass_margin"],
        prices={model: _parse_price(value) for model, value in raw["prices_per_1m_tokens"].items()},
        prices_checked_at=raw["prices_checked_at"],
        prices_source=raw["prices_source"],
    )
