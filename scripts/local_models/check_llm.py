"""로컬 LLM 서버(vLLM)가 켜져 있고 답을 하는지 점검한다. Python 3.8+ 표준 라이브러리만 쓴다.

VM 안에서 실행한다(서버가 Docker 다리 주소 172.17.0.1에만 열려 있으므로 VM 밖에서는 닿지 않는다).

    python3 -I scripts/local_models/check_llm.py

하는 일:
1. GET {base_url}/models: 서버가 켜져 있는지, --model 이름으로 모델을 내놓고 있는지 확인한다.
2. POST {base_url}/chat/completions: 지어낸 질문을 하나 보내 답이 오는지 확인한다.
3. 같은 주소에 지어낸 도구(tool) 하나를 붙여 보내, 모델이 도구를 부르는지 확인한다.
   팀 에이전트(src/agents/nodes.py)는 llm.bind_tools(tools)로 모든 요청에 도구 목록을 붙인다.
   서버를 tool calling 옵션 없이 켜면 2번은 통과해도 이 요청은 거부되므로 따로 점검한다.

기본 질문과 도구는 지어낸 것이다. RFP 원문을 넣지 않는다.
팀 코드(ChatOpenAI)도 같은 주소와 같은 요청 형식(OpenAI 호환 API)을 쓰므로,
이 점검이 통과하면 RFP_LOCAL_LLM_BASE_URL과 [llm] model만 맞추면 팀 코드에서도 부를 수 있다.
Docker 컨테이너 안에서 실행할 때는 --base-url http://host.docker.internal:8010/v1 을 준다(docs/local-models.md).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen as default_urlopen

DEFAULT_BASE_URL = "http://172.17.0.1:8010/v1"  # serve_llm.sh의 기본 주소(Docker 다리)
DEFAULT_MODEL = "qwen3.5-9b"                    # serve_llm.sh의 --served-model-name 기본값
# 지어낸 질문. 실제 RFP 내용이 아니다
DEFAULT_QUESTION = "가상의 공고에서 사업 기간이 '계약일로부터 8개월'이라면, 사업 기간은 몇 개월인가요? 한 문장으로 답하세요."
# 도구 호출 점검에 쓰는 지어낸 도구와 질문. 실제로 실행하는 함수는 없고, 모델이 "이 도구를 부르겠다"고 답하는지만 본다
TOOL_NAME = "find_project_period"
TOOL_QUESTION = "가상 공고 A의 사업 기간을 find_project_period 도구로 찾아 주세요."


class CheckError(Exception):
    """점검 실패. 화면에 한 줄로 보여 줄 이유를 담는다."""


@dataclass
class CheckResult:
    answer: str
    prompt_tokens: int | None
    completion_tokens: int | None
    seconds: float
    tool_name: str | None = None   # 3번 점검에서 모델이 부른 도구 이름


def build_chat_request(model: str, question: str) -> dict:
    """OpenAI 호환 /chat/completions 요청 본문을 만든다."""
    return {
        "model": model,
        "messages": [{"role": "user", "content": question}],
        "max_tokens": 200,
        "temperature": 0,
        # Qwen3.5는 기본으로 답하기 전에 "생각" 글을 길게 쓴다. 점검에서는 꺼서 짧게 답하게 한다.
        # (vLLM이 chat template에 넘겨 주는 값이다. 서버 기본값도 serve_llm.sh에서 끄지만, 한 번 더 적어 둔다)
        "chat_template_kwargs": {"enable_thinking": False},
    }


def build_tool_request(model: str) -> dict:
    """도구 하나를 붙인 /chat/completions 요청 본문. 팀 에이전트(LangChain bind_tools)가 보내는 모양과 같다.

    tool_choice는 적지 않는다(서버 기본값 auto). bind_tools도 적지 않기 때문이고,
    "required"로 보내면 서버가 tool calling 옵션 없이도 받아 줄 수 있어서 같은 문제를 잡지 못한다.
    """
    return {
        "model": model,
        "messages": [{"role": "user", "content": TOOL_QUESTION}],
        "tools": [{
            "type": "function",
            "function": {
                "name": TOOL_NAME,
                "description": "공고 이름을 받아 그 공고의 사업 기간을 찾는다.",
                "parameters": {"type": "object", "properties": {"notice": {"type": "string", "description": "공고 이름"}},
                               "required": ["notice"]},
            },
        }],
        "max_tokens": 200,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
    }


def _http_error_text(error: HTTPError) -> str:
    """HTTP 오류 응답에 서버가 적어 보낸 글. 읽을 수 없으면 빈 글."""
    try:
        return error.read().decode("utf-8", errors="replace")
    except Exception:  # 오류 응답 본문이 없거나 이미 닫힌 경우
        return ""


def check_tool_call(base: str, model: str, *, urlopen, timeout: float) -> str:
    """3) 도구를 붙인 요청을 보내고, 모델이 부른 도구 이름을 돌려준다. 실패하면 CheckError."""
    try:
        body = _request_json(urlopen, f"{base}/chat/completions", build_tool_request(model), timeout)
    except HTTPError as error:
        text = _http_error_text(error)
        if "tool" in text:
            # vLLM을 --enable-auto-tool-choice, --tool-call-parser 없이 켰을 때 나는 오류
            raise CheckError(f"서버가 도구(tools)가 든 요청을 거부했습니다(HTTP {error.code}). "
                             f"vLLM을 --enable-auto-tool-choice --tool-call-parser 옵션으로 켜야 팀 에이전트가 동작합니다. "
                             f"최신 serve_llm.sh로 서버를 다시 켜세요. 서버 메시지: {text[:200]}") from None
        raise
    try:
        message = body["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise CheckError(f"도구 요청의 응답 모양이 OpenAI 형식과 다릅니다: {str(body)[:200]}") from None
    calls = message.get("tool_calls") or []
    if not calls:
        # 파서가 모델의 도구 호출 형식을 읽지 못하면 호출 내용이 글(content)에 그대로 남는다
        raise CheckError("모델이 도구를 부르지 않았습니다. serve_llm.sh의 --tool-call-parser가 모델 형식과 맞는지 확인하세요. "
                         f"모델의 답: {str(message.get('content'))[:200]}")
    function = calls[0].get("function") or {}
    try:
        json.loads(function.get("arguments") or "")
    except ValueError:
        raise CheckError(f"도구 호출의 인자(arguments)가 JSON이 아닙니다: {str(function.get('arguments'))[:200]}") from None
    return str(function.get("name"))


def _request_json(urlopen, url: str, payload: dict | None, timeout: float) -> dict:
    """JSON 요청을 보내고 JSON 응답을 돌려준다. payload가 없으면 GET."""
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    # 로컬 vLLM은 key를 검사하지 않는다. 진짜 OpenAI key를 여기에 넣지 않는다
    headers = {"Content-Type": "application/json", "Authorization": "Bearer EMPTY"}
    request = Request(url, data=data, headers=headers, method="GET" if payload is None else "POST")
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check(base_url: str, model: str, question: str, *, urlopen=default_urlopen,
          timeout: float = 120.0) -> CheckResult:
    """서버 점검. 실패하면 CheckError를 낸다."""
    base = base_url.rstrip("/")

    # 1) 모델 이름 확인. 이름이 틀리면 생성 요청이 404로 실패하므로 먼저 알려 준다
    served = [item.get("id") for item in _request_json(urlopen, f"{base}/models", None, timeout).get("data", [])]
    if model not in served:
        raise CheckError(f"서버에 '{model}' 모델이 없습니다. 서버에 있는 이름: {', '.join(map(str, served)) or '(없음)'}. "
                         f"--model이나 configs의 [llm] model을 이 이름으로 맞추세요.")

    # 2) 지어낸 질문 하나로 답이 오는지 확인
    started = time.monotonic()
    body = _request_json(urlopen, f"{base}/chat/completions", build_chat_request(model, question), timeout)
    seconds = time.monotonic() - started
    try:
        answer = body["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError):
        raise CheckError(f"응답 모양이 OpenAI 형식과 다릅니다: {str(body)[:200]}") from None
    if not answer.strip():
        raise CheckError("답변이 비어 있습니다. 생각(thinking) 글만 쓰고 끝났을 수 있으니 "
                         "serve_llm.sh의 enable_thinking 설정과 max_tokens를 확인하세요.")
    usage = body.get("usage") or {}

    # 3) 도구를 붙인 요청. 팀 에이전트가 실제로 보내는 요청 모양이다
    tool_name = check_tool_call(base, model, urlopen=urlopen, timeout=timeout)
    return CheckResult(answer=answer.strip(), prompt_tokens=usage.get("prompt_tokens"),
                       completion_tokens=usage.get("completion_tokens"), seconds=seconds, tool_name=tool_name)


def main(argv: list[str] | None = None, *, urlopen=default_urlopen) -> int:
    parser = argparse.ArgumentParser(description="로컬 LLM 서버(vLLM) 점검")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"기본값 {DEFAULT_BASE_URL}")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"서버의 모델 이름. 기본값 {DEFAULT_MODEL}")
    parser.add_argument("--question", default=DEFAULT_QUESTION, help="보낼 질문(지어낸 문장만 쓰세요)")
    parser.add_argument("--timeout", type=float, default=120.0, help="요청 하나를 기다리는 최대 시간(초)")
    args = parser.parse_args(argv)

    try:
        result = check(args.base_url, args.model, args.question, urlopen=urlopen, timeout=args.timeout)
    except CheckError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 1
    except HTTPError as error:
        print(f"오류: 서버가 HTTP {error.code}로 답했습니다({args.base_url}).", file=sys.stderr)
        return 1
    except (URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        print(f"오류: 서버에 연결할 수 없습니다({args.base_url}: {reason}). "
              f"serve_llm.sh로 서버를 켰는지, 모델을 다 불러왔는지 확인하세요.", file=sys.stderr)
        return 1

    print(f"OK: {args.model} 응답 {result.seconds:.1f}초, "
          f"입력 토큰 {result.prompt_tokens}, 출력 토큰 {result.completion_tokens}")
    print(f"답변: {result.answer}")
    print(f"도구 호출 OK: 모델이 {result.tool_name} 도구를 불렀습니다(팀 에이전트가 쓰는 요청 형식)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
