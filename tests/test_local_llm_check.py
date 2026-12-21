"""로컬 LLM 서버 점검 스크립트(scripts/local_models/check_llm.py) 테스트.

실제 서버나 모델 없이, HTTP 요청을 보내는 함수(urlopen)를 가짜로 바꿔서 확인한다.
"""

import importlib.util
import io
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "local_models" / "check_llm.py"
spec = importlib.util.spec_from_file_location("check_llm", SCRIPT)
check_llm = importlib.util.module_from_spec(spec)
sys.modules["check_llm"] = check_llm  # dataclass가 자기 모듈을 찾을 수 있게 등록한다
spec.loader.exec_module(check_llm)


class FakeResponse(io.BytesIO):
    """urlopen이 돌려주는 응답 대신 쓰는 가짜. with 문으로 쓸 수 있다."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


TOOL_CALL = {"id": "call-1", "type": "function",
             "function": {"name": "find_project_period", "arguments": '{"notice": "가상 공고 A"}'}}
# vLLM을 tool calling 옵션 없이 켰을 때 도구가 든 요청에 돌려주는 실제 오류(동욱 님 리뷰, VM에서 재현)
TOOLS_OFF = '{"error": {"message": "\\"auto\\" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set", "code": 400}}'


def fake_server(models=("qwen3.5-9b",), content="계약일로부터 8개월입니다.", fail=None,
                tool_calls=(TOOL_CALL,), tool_content=None, tool_error=None):
    """주소별로 정해 둔 답을 돌려주는 가짜 urlopen. 받은 요청은 requests에 모아 둔다.

    도구(tools)가 든 요청에는 tool_calls로 답한다. tool_error를 주면 그 글로 HTTP 400을 낸다.
    """
    requests = []

    def urlopen(request, timeout=None):
        requests.append(request)
        if fail is not None:
            raise fail
        payload = json.loads(request.data.decode("utf-8")) if request.data else {}
        if request.full_url.endswith("/models"):
            body = {"data": [{"id": name} for name in models]}
        elif "tools" in payload:
            if tool_error is not None:
                raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(tool_error.encode("utf-8")))
            message = {"role": "assistant", "content": tool_content}
            if tool_calls:
                message["tool_calls"] = list(tool_calls)
            body = {"choices": [{"message": message}], "usage": {"prompt_tokens": 90, "completion_tokens": 20}}
        else:
            body = {"choices": [{"message": {"role": "assistant", "content": content}}],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 8}}
        return FakeResponse(json.dumps(body, ensure_ascii=False).encode("utf-8"))

    urlopen.requests = requests
    return urlopen


def test_chat_request_turns_off_thinking():
    # Qwen3.5는 기본으로 답하기 전에 "생각" 글을 길게 쓴다. 점검에서는 끄고 짧게 답하게 한다
    payload = check_llm.build_chat_request("qwen3.5-9b", "질문")
    assert payload["model"] == "qwen3.5-9b"
    assert payload["messages"][-1] == {"role": "user", "content": "질문"}
    assert payload["chat_template_kwargs"] == {"enable_thinking": False}


def test_check_success_calls_models_then_chat():
    urlopen = fake_server()
    result = check_llm.check("http://127.0.0.1:8010/v1", "qwen3.5-9b", "질문", urlopen=urlopen)
    assert result.answer == "계약일로부터 8개월입니다."
    assert result.prompt_tokens == 30 and result.completion_tokens == 8
    urls = [r.full_url for r in urlopen.requests]
    # 모델 이름 → 질문 → 도구를 붙인 질문 순서
    assert urls == ["http://127.0.0.1:8010/v1/models", "http://127.0.0.1:8010/v1/chat/completions",
                    "http://127.0.0.1:8010/v1/chat/completions"]
    assert result.tool_name == "find_project_period"
    sent = json.loads(urlopen.requests[1].data.decode("utf-8"))
    assert sent["model"] == "qwen3.5-9b"


# --- 도구 호출(tool calling) 점검 (PR #25 동욱 님 리뷰) ---
# 팀 에이전트(src/agents/nodes.py)는 llm.bind_tools(tools)로 모든 요청에 도구 목록을 붙인다.
# 서버를 tool calling 옵션 없이 켜면 이 요청만 HTTP 400으로 거부되므로, 점검에서도 같은 요청을 보내 본다.

def test_tool_request_looks_like_the_agents_request():
    payload = check_llm.build_tool_request("qwen3.5-9b")
    assert payload["model"] == "qwen3.5-9b"
    assert [tool["function"]["name"] for tool in payload["tools"]] == ["find_project_period"]
    # LangChain bind_tools처럼 tool_choice를 적지 않는다(서버 기본값 auto). "required"로 보내면
    # 서버가 tool calling 옵션 없이도 받아 줄 수 있어서 같은 문제를 잡지 못한다
    assert "tool_choice" not in payload
    assert payload["chat_template_kwargs"] == {"enable_thinking": False}


def test_server_without_tool_options_gives_flag_hint():
    urlopen = fake_server(tool_error=TOOLS_OFF)
    with pytest.raises(check_llm.CheckError, match="--enable-auto-tool-choice") as error:
        check_llm.check("http://127.0.0.1:8010/v1", "qwen3.5-9b", "질문", urlopen=urlopen)
    assert "serve_llm.sh" in str(error.value)


def test_tool_call_left_in_text_is_an_error():
    # --tool-call-parser가 모델 형식과 다르면 서버가 도구 호출을 읽지 못하고 글(content)에 그대로 남긴다
    urlopen = fake_server(tool_calls=(), tool_content="<tool_call><function=find_project_period>...")
    with pytest.raises(check_llm.CheckError, match="--tool-call-parser"):
        check_llm.check("http://127.0.0.1:8010/v1", "qwen3.5-9b", "질문", urlopen=urlopen)


def test_tool_call_with_broken_arguments_is_an_error():
    broken = {**TOOL_CALL, "function": {"name": "find_project_period", "arguments": "{notice:"}}
    with pytest.raises(check_llm.CheckError, match="JSON"):
        check_llm.check("http://127.0.0.1:8010/v1", "qwen3.5-9b", "질문", urlopen=fake_server(tool_calls=(broken,)))


def test_base_url_with_trailing_slash():
    urlopen = fake_server()
    check_llm.check("http://127.0.0.1:8010/v1/", "qwen3.5-9b", "질문", urlopen=urlopen)
    assert urlopen.requests[0].full_url == "http://127.0.0.1:8010/v1/models"


def test_model_name_not_served_lists_real_names():
    # configs의 model 이름과 서버의 --served-model-name이 다르면, 서버에 있는 이름을 알려 준다
    urlopen = fake_server(models=("other-model",))
    with pytest.raises(check_llm.CheckError, match="other-model"):
        check_llm.check("http://127.0.0.1:8010/v1", "qwen3.5-9b", "질문", urlopen=urlopen)
    assert len(urlopen.requests) == 1  # 이름이 틀리면 생성 요청은 보내지 않는다


def test_empty_answer_is_an_error():
    with pytest.raises(check_llm.CheckError, match="답변이 비어"):
        check_llm.check("http://127.0.0.1:8010/v1", "qwen3.5-9b", "질문", urlopen=fake_server(content=""))


def test_main_prints_answer(capsys):
    code = check_llm.main([], urlopen=fake_server())
    out = capsys.readouterr().out
    assert code == 0
    assert "계약일로부터 8개월입니다." in out and "qwen3.5-9b" in out
    assert "도구 호출 OK" in out and "find_project_period" in out


def test_main_default_question_is_made_up_and_url_is_local():
    # 기본 질문은 지어낸 문장이고(RFP 원문이 아님), 기본 주소는 serve_llm.sh의 기본값인 Docker 다리 주소
    # (VM 안과 VM의 컨테이너에서만 닿고 인터넷에서는 닿지 않는다)
    urlopen = fake_server()
    check_llm.main([], urlopen=urlopen)
    assert urlopen.requests[0].full_url.startswith("http://172.17.0.1:8010/v1")
    sent = json.loads(urlopen.requests[1].data.decode("utf-8"))
    assert sent["messages"][-1]["content"] == check_llm.DEFAULT_QUESTION


def test_main_server_not_running_gives_one_line_hint(capsys):
    code = check_llm.main([], urlopen=fake_server(fail=URLError(ConnectionRefusedError(111, "refused"))))
    err = capsys.readouterr().err
    assert code == 1
    assert "서버에 연결할 수 없습니다" in err and "serve_llm.sh" in err
    assert "Traceback" not in err


def test_main_options_change_url_and_model():
    urlopen = fake_server(models=("my-model",))
    code = check_llm.main(["--base-url", "http://127.0.0.1:9000/v1", "--model", "my-model",
                           "--question", "지어낸 질문"], urlopen=urlopen)
    assert code == 0
    assert urlopen.requests[0].full_url == "http://127.0.0.1:9000/v1/models"


def test_compose_can_reach_the_vm_server_by_the_documented_name():
    # Docker Compose의 api 컨테이너에서는 127.0.0.1이 컨테이너 자신이라 VM의 vLLM에 닿지 않는다(PR #25 리뷰).
    # 문서가 알려 주는 주소(host.docker.internal)를 compose.yaml이 Docker 다리 주소로 이어 주는지 확인한다
    root = SCRIPT.parents[2]
    compose = (root / "compose.yaml").read_text(encoding="utf-8")
    guide = (root / "docs" / "local-models.md").read_text(encoding="utf-8")
    assert '"host.docker.internal:host-gateway"' in compose
    assert "http://host.docker.internal:8010/v1" in guide and "http://172.17.0.1:8010/v1" in guide
