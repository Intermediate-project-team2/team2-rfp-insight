"""토큰 세기, 비용 계산, 실행 1번의 비용 상한.

팀 전체 OpenAI 한도가 $20이라서, 채점 모델에게 보내기 전에 비용을 미리 계산하고
보내는 중에도 상한을 넘기 전에 멈춘다(설계 5-9).
"""

import json
import math
from functools import lru_cache

import tiktoken

from .schema import Verdict
from .settings import JudgeConfig, Price

# gpt-6.1-terra 전용 인코딩 이름을 몰라서, 최근 OpenAI 모델이 쓰는 o200k_base로 센다
ENCODING_NAME = "o200k_base"
# 메시지 포장(역할 표시 등) 몫으로 프롬프트 토큰에 10%를 더한다
SCHEMA_MARGIN = 1.1
# 응답 형식(Verdict의 JSON 스키마)은 프롬프트와 함께 보내진다. OpenAI가 strict 형식으로 바꾸면서
# 더 길어지므로(측정: 247 → 352토큰) 스키마 토큰의 2배를 잡는다
RESPONSE_FORMAT_FACTOR = 2


@lru_cache(maxsize=1)  # 인코딩은 한 번만 불러와서 다시 쓴다
def _encoding():
    # 처음 한 번은 인코딩 파일을 인터넷에서 내려받아 저장한다(OpenAI API 호출이 아니고 보내는 데이터도 없음)
    return tiktoken.get_encoding(ENCODING_NAME)


def count_tokens(text: str) -> int:
    """글의 토큰 수."""
    return len(_encoding().encode(text))


@lru_cache(maxsize=1)
def response_format_tokens() -> int:
    """응답 형식(JSON 스키마) 몫의 토큰. 문항마다 같으므로 한 번만 센다."""
    schema = json.dumps(Verdict.model_json_schema(), ensure_ascii=False)
    return count_tokens(schema) * RESPONSE_FORMAT_FACTOR


def estimate_input_tokens(prompt: str) -> int:
    """채점 모델에게 보낼 입력 토큰의 예상값(넉넉하게).

    프롬프트 토큰 × 1.1(올림) + 응답 형식 몫. 프롬프트가 짧아도 응답 형식 몫은 늘 들어간다.
    """
    return math.ceil(count_tokens(prompt) * SCHEMA_MARGIN) + response_format_tokens()


def call_cost_usd(price: Price, input_tokens: int, output_tokens: int) -> float:
    """호출 1번의 비용(달러). 단가는 100만 토큰당이므로 1,000,000으로 나눈다."""
    return (input_tokens * price.input + output_tokens * price.output) / 1_000_000


def price_warning(config: JudgeConfig) -> str:
    """단가를 공식 가격표로 확인하지 않았으면 비용 뒤에 붙일 경고."""
    return "" if config.prices_checked_at else " (단가 미확인)"


class Budget:
    """실행 1번의 비용 상한.

    다음 문항을 보내기 전에 "지금까지 쓴 돈 + 이 문항의 최대 예상 비용"이 상한 안인지 확인한다.
    """

    def __init__(self, limit_usd: float):
        self.limit_usd = limit_usd
        self.spent_usd = 0.0

    def can_afford(self, next_max_usd: float) -> bool:
        """다음 문항을 보내도 상한을 넘지 않으면 True."""
        # 0.95 + 0.05 같은 소수 계산의 아주 작은 오차 때문에 막히지 않도록 1e-9만큼 여유를 둔다
        return self.spent_usd + next_max_usd <= self.limit_usd + 1e-9

    def add(self, usd: float) -> None:
        """실제로 쓴 비용을 더한다."""
        self.spent_usd += usd
