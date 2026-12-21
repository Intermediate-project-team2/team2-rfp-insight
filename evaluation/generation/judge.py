"""채점 모델 호출: ChatOpenAI로 gpt-6.1-terra를 부르고, 응답과 사용 토큰을 돌려준다.

채점 흐름(runner.py)은 Judge 인터페이스만 알고, 진짜 채점 모델(OpenAIJudge)인지 가짜(FakeJudge)인지 모른다.
그래서 테스트에서는 가짜 채점 모델을 넣어 API를 부르지 않고 채점 흐름을 확인할 수 있다.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import openai
from dotenv import dotenv_values

from .schema import Verdict
from .settings import JudgeConfig

# 켜져 있으면 프롬프트(RFP 원문 포함)가 외부 기록 서비스로 나갈 수 있는 설정.
# langsmith는 LANGSMITH_/LANGCHAIN_ 두 접두사 × TRACING_V2/TRACING 두 이름, 모두 4개를 본다
# (langsmith/utils.py의 tracing_is_enabled). 하나만 켜져 있어도 기록되므로 4개 모두 검사한다.
TRACING_VARIABLES = ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2")
TRUE_WORDS = ("true", "1", "yes")


@dataclass(frozen=True)
class JudgeResult:
    """채점 모델 호출 1번의 결과."""

    verdict: Verdict | None   # 형식에 맞는 응답. 형식 오류면 None
    error: str | None         # 형식 오류 설명. 성공이면 None
    input_tokens: int         # 비용 계산용 실제 사용량 (모르면 0)
    output_tokens: int


class Judge(Protocol):
    """채점 모델이 갖춰야 할 모양. judge(prompt)만 있으면 된다.

    Protocol: "이런 함수를 가진 객체면 무엇이든 된다"는 약속. 상속하지 않아도 된다.
    """

    def judge(self, prompt: str) -> JudgeResult: ...


class JudgeFatalError(RuntimeError):
    """인증 실패, 권한 없음, 사용 한도 초과. 다음 문항도 같은 오류가 날 것이므로 전체 실행을 멈춘다."""


class JudgeCallError(RuntimeError):
    """그 밖의 API 오류(서버 오류, 연결 끊김 등). 재시도 후에도 실패하면 그 문항만 "채점 못 함"."""


class JudgeSetupError(RuntimeError):
    """호출 전에 막는 문제: 키 없음, 외부 기록 켜짐."""


def check_tracing_off(environ: Mapping[str, str], env_file_values: Mapping[str, str | None]) -> None:
    """LangSmith 같은 외부 기록 도구가 켜져 있으면 실행을 거부한다(RFP 원문이 밖으로 나가지 않게)."""
    for name in TRACING_VARIABLES:
        # 환경 변수에 있으면 그 값이 .env보다 우선한다(src/config.py와 같은 규칙)
        value = environ[name] if name in environ else env_file_values.get(name)
        if value is not None and value.strip().lower() in TRUE_WORDS:
            raise JudgeSetupError(f"{name}이(가) 켜져 있습니다. 채점 내용이 외부로 기록되지 않도록 끄고 다시 실행하세요.")


def load_api_key(env_file: Path, environ: Mapping[str, str]) -> str:
    """OPENAI_API_KEY를 환경 변수 → .env 순서로 찾는다. 키 값은 어디에도 출력하지 않는다."""
    key = environ.get("OPENAI_API_KEY") or dotenv_values(env_file).get("OPENAI_API_KEY")
    if not key:  # 없거나 빈 값
        raise JudgeSetupError("OPENAI_API_KEY가 없습니다. .env에 넣으세요.")
    return key


def _build_chat(config: JudgeConfig, api_key: str) -> Any:
    """진짜 ChatOpenAI를 만든다. 객체만 만들고, 여기서는 네트워크를 쓰지 않는다."""
    # 무거운 패키지라 실제로 필요할 때만 불러온다
    from langchain_openai import ChatOpenAI

    extra = {"temperature": config.temperature} if config.temperature is not None else {}
    chat = ChatOpenAI(
        model=config.judge_model,
        api_key=api_key,
        reasoning_effort=config.reasoning_effort,
        max_tokens=config.max_output_tokens,  # 응답 최대 길이(추론 토큰 포함)
        max_retries=2,   # 연결 끊김·서버 오류·속도 제한은 ChatOpenAI가 2번까지 다시 시도한다
        timeout=120,     # 2분 안에 답이 없으면 실패로 본다
        **extra,
    )
    # Structured Outputs: OpenAI가 Verdict 모양의 JSON으로만 답하게 한다.
    # include_raw=True: 원래 응답(토큰 사용량이 들어 있음)도 함께 받는다.
    # 콜백(Langfuse 등 외부 기록)은 붙이지 않는다.
    return chat.with_structured_output(Verdict, method="json_schema", strict=True, include_raw=True)


class OpenAIJudge:
    """gpt-6.1-terra 채점 모델. chat을 넘기면(테스트) 그것을 쓰고, 안 넘기면 진짜 ChatOpenAI를 만든다."""

    def __init__(self, config: JudgeConfig, api_key: str, chat: Any = None):
        self.config = config
        self.chat = chat if chat is not None else _build_chat(config, api_key)

    def judge(self, prompt: str) -> JudgeResult:
        try:
            result = self.chat.invoke(prompt)
        except openai.APIError as error:
            raise _classify(error) from None
        except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as error:
            # 응답이 max_output_tokens에서 잘렸거나(Length) 안전 필터에 걸린(ContentFilter) 경우.
            # API 오류가 아니라 "형식에 맞는 답을 못 받음"이므로 형식 오류로 돌려준다 → 한 번 더 부른다.
            # 토큰은 이미 썼으므로 오류 안의 사용량을 읽어 비용에 넣는다.
            completion = getattr(error, "completion", None)
            usage = getattr(completion, "usage", None)
            return JudgeResult(
                None,
                f"채점 모델 응답 형식 오류: {type(error).__name__}",
                getattr(usage, "prompt_tokens", 0) or 0,
                getattr(usage, "completion_tokens", 0) or 0,
            )

        # result 모양: {"raw": 원래 응답, "parsed": Verdict 또는 None, "parsing_error": 오류 또는 None}
        usage = getattr(result.get("raw"), "usage_metadata", None) or {}
        input_tokens = usage.get("input_tokens", 0) or 0
        output_tokens = usage.get("output_tokens", 0) or 0
        parsed = result.get("parsed")
        if isinstance(parsed, Verdict) and result.get("parsing_error") is None:
            return JudgeResult(parsed, None, input_tokens, output_tokens)
        # 형식 오류: 오류 내용에는 응답 글이 섞일 수 있으므로 종류 이름만 남긴다
        error = result.get("parsing_error")
        reason = type(error).__name__ if error is not None else "응답 없음"
        return JudgeResult(None, f"채점 모델 응답 형식 오류: {reason}", input_tokens, output_tokens)


def _classify(error: openai.APIError) -> RuntimeError:
    """openai 오류를 "전체 중지"와 "이 문항만 실패"로 나눈다. 메시지에는 오류 종류 이름만 넣는다."""
    kind = type(error).__name__
    if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return JudgeFatalError(f"API 키나 권한 문제로 멈춥니다({kind}).")
    # 429 오류 중 "insufficient_quota"는 한도를 다 쓴 것(기다려도 안 풀림), 나머지는 잠깐 바쁜 것
    if isinstance(error, openai.RateLimitError) and getattr(error, "code", None) == "insufficient_quota":
        return JudgeFatalError(f"OpenAI 사용 한도를 넘어 멈춥니다({kind}).")
    # 메시지는 오류 종류 이름만. 채점 결과에 "API 오류: {종류}"로 적힌다
    return JudgeCallError(kind)
