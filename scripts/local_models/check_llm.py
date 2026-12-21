"""로컬 LLM 서버(vLLM)가 켜져 있고 답을 하는지 점검한다. Python 3.8+ 표준 라이브러리만 쓴다.

VM 안에서 실행한다(서버가 127.0.0.1에만 열려 있으므로 VM 밖에서는 닿지 않는다).

    python3 -I scripts/local_models/check_llm.py

하는 일:
1. GET {base_url}/models: 서버가 켜져 있는지, --model 이름으로 모델을 내놓고 있는지 확인한다.
2. POST {base_url}/chat/completions: 지어낸 질문을 하나 보내 답이 오는지 확인한다.

기본 질문은 지어낸 문장이다. RFP 원문을 넣지 않는다.
팀 코드(ChatOpenAI)도 같은 주소와 같은 요청 형식(OpenAI 호환 API)을 쓰므로,
이 점검이 통과하면 RFP_LOCAL_LLM_BASE_URL과 [llm] model만 맞추면 팀 코드에서도 부를 수 있다.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen as default_urlopen

DEFAULT_BASE_URL = "http://127.0.0.1:8010/v1"   # serve_llm.sh의 기본 주소
DEFAULT_MODEL = "qwen3.5-9b"                    # serve_llm.sh의 --served-model-name 기본값
# 지어낸 질문. 실제 RFP 내용이 아니다
DEFAULT_QUESTION = "가상의 공고에서 사업 기간이 '계약일로부터 8개월'이라면, 사업 기간은 몇 개월인가요? 한 문장으로 답하세요."


class CheckError(Exception):
    """점검 실패. 화면에 한 줄로 보여 줄 이유를 담는다."""


@dataclass
class CheckResult:
    answer: str
    prompt_tokens: int | None
    completion_tokens: int | None
    seconds: float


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
    return CheckResult(answer=answer.strip(), prompt_tokens=usage.get("prompt_tokens"),
                       completion_tokens=usage.get("completion_tokens"), seconds=seconds)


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
    return 0


if __name__ == "__main__":
    sys.exit(main())
