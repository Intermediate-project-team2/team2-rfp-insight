"""로컬 LLM 서버 점검 스크립트(scripts/local_models/check_llm.py) 테스트.

실제 서버나 모델 없이, HTTP 요청을 보내는 함수(urlopen)를 가짜로 바꿔서 확인한다.
"""

import importlib.util
import io
import json
from pathlib import Path
import sys
from urllib.error import URLError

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


def fake_server(models=("qwen3.5-9b",), content="계약일로부터 8개월입니다.", fail=None):
    """주소별로 정해 둔 답을 돌려주는 가짜 urlopen. 받은 요청은 requests에 모아 둔다."""
    requests = []

    def urlopen(request, timeout=None):
        requests.append(request)
        if fail is not None:
            raise fail
        if request.full_url.endswith("/models"):
            body = {"data": [{"id": name} for name in models]}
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
    assert urls == ["http://127.0.0.1:8010/v1/models", "http://127.0.0.1:8010/v1/chat/completions"]
    sent = json.loads(urlopen.requests[1].data.decode("utf-8"))
    assert sent["model"] == "qwen3.5-9b"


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


def test_main_default_question_is_made_up_and_url_is_local():
    # 기본 질문은 지어낸 문장이고(RFP 원문이 아님), 기본 주소는 VM 안에서만 열리는 127.0.0.1:8010
    urlopen = fake_server()
    check_llm.main([], urlopen=urlopen)
    assert urlopen.requests[0].full_url.startswith("http://127.0.0.1:8010/v1")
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
