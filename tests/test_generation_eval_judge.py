"""채점 모델 호출 테스트. 진짜 ChatOpenAI 대신 StubChat을 넣으므로 API를 부르지 않는다.

openai 오류 객체는 지어낸 httpx 응답으로 만든다(네트워크를 쓰지 않음).
"""

from types import SimpleNamespace

import httpx
import openai
import pytest

from evaluation.generation.judge import (
    JudgeCallError,
    JudgeFatalError,
    JudgeResult,
    JudgeSetupError,
    TRACING_VARIABLES,
    OpenAIJudge,
    check_tracing_off,
    load_api_key,
)
from generation_eval_helpers import FakeJudge, make_config, make_verdict


class StubChat:
    """ChatOpenAI.with_structured_output(...)이 만든 객체 대신 쓰는 가짜.

    invoke(prompt)에서 주어진 dict를 돌려주거나, 예외가 주어지면 던진다.
    """

    def __init__(self, result):
        self.result = result
        self.prompts = []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _response(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))


def _judge_with(result) -> OpenAIJudge:
    return OpenAIJudge(make_config(), "test-key", chat=StubChat(result))


# --- 외부 기록 막기 ---

def test_tracing_on_is_refused():
    with pytest.raises(JudgeSetupError):
        check_tracing_off({"LANGSMITH_TRACING": "true"}, {})
    with pytest.raises(JudgeSetupError):
        check_tracing_off({}, {"LANGCHAIN_TRACING_V2": "1"})
    # 환경 변수가 .env보다 우선한다 → 꺼져 있으므로 통과
    check_tracing_off({"LANGSMITH_TRACING": "false"}, {"LANGSMITH_TRACING": "true"})


@pytest.mark.parametrize("name", [
    "LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2",
])
def test_every_tracing_variable_is_refused(name):
    # langsmith는 네 이름 중 하나만 켜져 있어도 기록을 시작한다. 환경 변수와 .env 양쪽 모두 막아야 한다
    with pytest.raises(JudgeSetupError, match=name):
        check_tracing_off({name: "true"}, {})
    with pytest.raises(JudgeSetupError, match=name):
        check_tracing_off({}, {name: "true"})


def test_tracing_variables_match_what_langsmith_reads():
    # langsmith가 실제로 보는 이름: {LANGSMITH, LANGCHAIN} × {TRACING_V2, TRACING} (langsmith/utils.py의 tracing_is_enabled)
    # langsmith를 올렸을 때 이름이 바뀌면 이 테스트가 알려 준다
    from langsmith import utils

    utils.get_env_var.cache_clear()  # get_env_var는 결과를 기억하므로 먼저 지운다
    for name in TRACING_VARIABLES:
        with pytest.MonkeyPatch.context() as mp:
            for other in TRACING_VARIABLES:
                mp.delenv(other, raising=False)
            mp.setenv(name, "true")
            utils.get_env_var.cache_clear()
            assert utils.tracing_is_enabled(ctx={"enabled": None}) is True, name
    utils.get_env_var.cache_clear()


def test_tracing_check_ignores_case_and_empty_values():
    with pytest.raises(JudgeSetupError):
        check_tracing_off({"LANGSMITH_TRACING": "YES"}, {})
    check_tracing_off({}, {"LANGSMITH_TRACING": None, "LANGCHAIN_TRACING_V2": ""})


# --- API 키 ---

def test_api_key_missing_message_has_no_value(tmp_path):
    with pytest.raises(JudgeSetupError, match="OPENAI_API_KEY"):
        load_api_key(tmp_path / ".env", {})


def test_api_key_environ_wins(tmp_path):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=file-key\n", encoding="utf-8")
    assert load_api_key(tmp_path / ".env", {"OPENAI_API_KEY": "env-key"}) == "env-key"


def test_api_key_falls_back_to_env_file(tmp_path):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=file-key\n", encoding="utf-8")
    assert load_api_key(tmp_path / ".env", {}) == "file-key"


def test_api_key_empty_value_counts_as_missing(tmp_path):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=\n", encoding="utf-8")
    with pytest.raises(JudgeSetupError, match="OPENAI_API_KEY"):
        load_api_key(tmp_path / ".env", {"OPENAI_API_KEY": ""})


# --- 응답 읽기 ---

def test_openai_judge_parses_and_reads_usage():
    raw = SimpleNamespace(usage_metadata={"input_tokens": 120, "output_tokens": 30})
    r = _judge_with({"raw": raw, "parsed": make_verdict(), "parsing_error": None}).judge("p")
    assert r.verdict == make_verdict() and r.error is None and (r.input_tokens, r.output_tokens) == (120, 30)


def test_openai_judge_sends_prompt_as_is():
    chat = StubChat({"raw": SimpleNamespace(usage_metadata=None), "parsed": make_verdict(), "parsing_error": None})
    OpenAIJudge(make_config(), "test-key", chat=chat).judge("프롬프트 글")
    assert chat.prompts == ["프롬프트 글"]


def test_openai_judge_reports_parsing_error():
    r = _judge_with({"raw": SimpleNamespace(usage_metadata=None), "parsed": None,
                     "parsing_error": ValueError("x")}).judge("p")
    assert r.verdict is None and r.error and r.input_tokens == 0


def test_openai_judge_parsing_error_keeps_usage():
    # 형식이 틀려도 토큰은 이미 썼으므로 비용 계산을 위해 남긴다
    raw = SimpleNamespace(usage_metadata={"input_tokens": 50, "output_tokens": 7})
    r = _judge_with({"raw": raw, "parsed": None, "parsing_error": ValueError("x")}).judge("p")
    assert (r.input_tokens, r.output_tokens) == (50, 7)


# --- 오류 분류 ---

def test_auth_error_is_fatal():
    err = openai.AuthenticationError("no", response=_response(401), body=None)
    with pytest.raises(JudgeFatalError):
        _judge_with(err).judge("p")


def test_permission_error_is_fatal():
    err = openai.PermissionDeniedError("no", response=_response(403), body=None)
    with pytest.raises(JudgeFatalError):
        _judge_with(err).judge("p")


def test_server_error_is_call_error():
    err = openai.InternalServerError("x", response=_response(500), body=None)
    with pytest.raises(JudgeCallError):
        _judge_with(err).judge("p")


def test_connection_error_is_call_error():
    err = openai.APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))
    with pytest.raises(JudgeCallError):
        _judge_with(err).judge("p")


def test_quota_exceeded_is_fatal_but_rate_limit_is_not():
    quota = openai.RateLimitError("q", response=_response(429), body={"code": "insufficient_quota"})
    busy = openai.RateLimitError("r", response=_response(429), body={"code": "rate_limit_exceeded"})
    with pytest.raises(JudgeFatalError):
        _judge_with(quota).judge("p")
    with pytest.raises(JudgeCallError):
        _judge_with(busy).judge("p")


def test_error_message_has_only_error_type():
    # 오류 메시지에는 종류 이름만 넣는다(응답 내용이나 키가 섞이지 않게)
    err = openai.InternalServerError("비밀 내용 test-key", response=_response(500), body=None)
    with pytest.raises(JudgeCallError) as info:
        _judge_with(err).judge("p")
    assert "InternalServerError" in str(info.value)
    assert "비밀" not in str(info.value) and "test-key" not in str(info.value)


# --- 테스트 도우미 ---

def test_fake_judge_returns_in_order_and_records_prompts():
    first = JudgeResult(make_verdict(), None, 10, 2)
    fake = FakeJudge([first, JudgeCallError("x")])
    assert fake.judge("a") is first
    with pytest.raises(JudgeCallError):
        fake.judge("b")
    assert fake.prompts == ["a", "b"]


# --- 검토 후 추가: 잘린 응답, 안전 필터 ---

def _cut_completion(finish_reason: str, usage=None):
    """finish_reason이 length(최대 길이에서 잘림)나 content_filter(안전 필터)인 지어낸 응답."""
    from openai.types.chat import ChatCompletion

    data = {"id": "x", "object": "chat.completion", "created": 0, "model": "gpt-6.1-terra",
            "choices": [{"index": 0, "finish_reason": finish_reason,
                         "message": {"role": "assistant", "content": '{"reason": "'}}]}
    if usage is not None:
        data["usage"] = usage
    return ChatCompletion.model_validate(data)


def test_length_cut_is_format_error_with_usage():
    # 응답이 max_output_tokens에서 잘리면 openai가 LengthFinishReasonError를 던진다(APIError 아님)
    usage = {"prompt_tokens": 900, "completion_tokens": 1000, "total_tokens": 1900}
    err = openai.LengthFinishReasonError(completion=_cut_completion("length", usage))
    r = _judge_with(err).judge("p")
    assert r.verdict is None and "LengthFinishReasonError" in r.error
    assert r.error.startswith("채점 모델 응답 형식 오류")
    assert (r.input_tokens, r.output_tokens) == (900, 1000)  # 쓴 토큰은 비용에 넣는다


def test_content_filter_is_format_error():
    err = openai.ContentFilterFinishReasonError()
    r = _judge_with(err).judge("p")
    assert r.verdict is None and "ContentFilterFinishReasonError" in r.error and r.input_tokens == 0


def test_length_cut_without_usage_counts_zero():
    err = openai.LengthFinishReasonError(completion=_cut_completion("length"))
    assert _judge_with(err).judge("p").output_tokens == 0
