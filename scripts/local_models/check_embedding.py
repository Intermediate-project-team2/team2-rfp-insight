"""로컬 임베딩 서버(vLLM)가 켜져 있고 제대로 된 벡터를 주는지 점검한다. Python 3.8+ 표준 라이브러리만 쓴다.

VM 안에서 실행한다(서버가 Docker 다리 주소 172.17.0.1에만 열려 있으므로 VM 밖에서는 닿지 않는다).

    python3 -I scripts/local_models/check_embedding.py

하는 일:
1. GET {base_url}/models: 서버가 켜져 있는지, --model 이름으로 모델을 내놓고 있는지 확인한다.
2. POST {base_url}/embeddings: 지어낸 문장 3개(질문, 관련 있는 문장, 관련 없는 문장)를 보내 벡터를 받는다.
3. 벡터의 개수, 길이, 숫자가 정상인지 본다.
4. 질문이 관련 있는 문장과 더 가까운지 본다. 접속은 되는데 벡터가 엉뚱한 경우를 잡기 위해서다.

문장은 모두 지어낸 것이다. RFP 원문을 넣지 않는다.

이 점검은 서버가 맞는지를 본다. 팀 코드가 아래 2가지를 지키는지는 알 수 없다(docs/local-models.md).
- 글을 그대로 보낸다(OpenAIEmbeddings에는 check_embedding_ctx_length=False).
- 질문에만 앞에 "query: "를 붙인다.

Docker 컨테이너에는 scripts/ 폴더가 없으므로 파일 내용을 넣어 실행한다. 그래서 check_llm.py와 비슷한 코드가 있어도
불러 쓰지 않고, 이 파일 하나로 돌게 했다.

    docker compose exec -T api python - --base-url http://host.docker.internal:8011/v1 < scripts/local_models/check_embedding.py
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen as default_urlopen

DEFAULT_BASE_URL = "http://172.17.0.1:8011/v1"  # serve_embedding.sh의 기본 주소(Docker 다리)
DEFAULT_MODEL = "pixie-rune-v1.5"               # serve_embedding.sh의 --served-model-name 기본값
# PIXIE 모델의 규칙(모델의 config_sentence_transformers.json): 질문에만 이 글을 앞에 붙인다. 문서에는 붙이지 않는다
QUERY_PREFIX = "query: "
# 지어낸 문장. 실제 RFP 내용이 아니다
QUESTION = "가상 공고의 사업 기간은 몇 개월인가요?"
RELATED = "가상 공고의 사업 기간은 계약일로부터 8개월입니다."
UNRELATED = "오늘 구내식당 점심 메뉴는 비빔밥과 된장국입니다."


class CheckError(Exception):
    """점검 실패. 화면에 한 줄로 보여 줄 이유를 담는다."""


@dataclass
class CheckResult:
    dimensions: int    # 벡터 길이(숫자가 몇 개인지)
    related: float     # 질문과 관련 있는 문장의 유사도
    unrelated: float   # 질문과 관련 없는 문장의 유사도
    seconds: float


def build_embedding_request(model: str) -> dict:
    """OpenAI 호환 /embeddings 요청 본문을 만든다. 글은 토큰 번호로 바꾸지 않고 그대로 보낸다."""
    return {
        "model": model,
        "input": [QUERY_PREFIX + QUESTION, RELATED, UNRELATED],
        "encoding_format": "float",  # 벡터를 숫자 목록으로 받는다
    }


def cosine(a: list[float], b: list[float]) -> float:
    """두 벡터의 코사인 유사도. 방향이 같으면 1, 관계가 없으면 0에 가깝다. 팀의 Chroma 검색도 이 값을 기준으로 한다."""
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.hypot(*a) * math.hypot(*b))


def _request_json(urlopen, url: str, payload: dict | None, timeout: float) -> dict:
    """JSON 요청을 보내고 JSON 응답을 돌려준다. payload가 없으면 GET."""
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    # 로컬 vLLM은 key를 검사하지 않는다. 진짜 OpenAI key를 여기에 넣지 않는다
    headers = {"Content-Type": "application/json", "Authorization": "Bearer EMPTY"}
    request = Request(url, data=data, headers=headers, method="GET" if payload is None else "POST")
    with urlopen(request, timeout=timeout) as response:
        text = response.read()
    try:
        body = json.loads(text.decode("utf-8"))
    except ValueError:
        # 예: 포트를 잘못 적어 JupyterHub(8000)의 웹 페이지가 온 경우
        raise CheckError(f"JSON이 아닌 답이 왔습니다({url}). 임베딩 서버의 주소가 맞는지 확인하세요.") from None
    if not isinstance(body, dict):
        raise CheckError(f"응답 모양이 OpenAI 형식과 다릅니다: {str(body)[:200]}")
    return body


def _read_vectors(body: dict, count: int) -> list[list[float]]:
    """응답에서 벡터를 보낸 글 순서대로 꺼내고, 쓸 수 있는 벡터인지 확인한다."""
    try:
        # 순서를 믿지 않고, 몇 번째 글의 벡터인지 알려 주는 index로 맞춘다
        by_index = {item["index"]: item["embedding"] for item in body["data"]}
    except (KeyError, TypeError):
        raise CheckError(f"응답 모양이 OpenAI 형식과 다릅니다: {str(body)[:200]}") from None
    if sorted(by_index) != list(range(count)):
        raise CheckError(f"글 {count}개를 보냈으므로 벡터도 {count}개여야 하는데 {len(by_index)}개가 왔습니다.")

    vectors = [by_index[i] for i in range(count)]
    # 계산이 깨진 값(NaN)은 서버에 따라 null(None)로도 온다. isfinite는 숫자만 받으므로 숫자인지 먼저 본다
    if not all(isinstance(vector, list) and all(isinstance(number, (int, float)) and math.isfinite(number)
                                                for number in vector) for vector in vectors):
        raise CheckError("벡터에 정상적인 숫자가 아닌 값(NaN, 무한대, null)이 있습니다.")
    lengths = [len(vector) for vector in vectors]
    if len(set(lengths)) != 1:
        raise CheckError(f"벡터의 길이가 서로 다릅니다: {lengths}")
    if not all(any(vector) for vector in vectors):
        raise CheckError("값이 모두 0인 벡터가 있습니다.")
    return vectors


def check(base_url: str, model: str, *, urlopen=default_urlopen, timeout: float = 60.0) -> CheckResult:
    """서버 점검. 실패하면 CheckError를 낸다."""
    base = base_url.rstrip("/")

    # 1) 모델 이름 확인. 이름이 틀리면 임베딩 요청이 404로 실패하므로 먼저 알려 준다
    served = [item.get("id") for item in _request_json(urlopen, f"{base}/models", None, timeout).get("data", [])]
    if model not in served:
        raise CheckError(f"서버에 '{model}' 모델이 없습니다. 서버에 있는 이름: {', '.join(map(str, served)) or '(없음)'}. "
                         f"주소의 포트(임베딩 8011, LLM 8010)와 --model을 확인하세요.")

    # 2) 문장 3개를 한 번에 보내 벡터를 받는다
    payload = build_embedding_request(model)
    started = time.monotonic()
    body = _request_json(urlopen, f"{base}/embeddings", payload, timeout)
    seconds = time.monotonic() - started

    # 3) 벡터가 정상인지, 4) 질문이 관련 있는 문장과 더 가까운지 본다
    question, related, unrelated = _read_vectors(body, len(payload["input"]))
    result = CheckResult(dimensions=len(question), related=cosine(question, related),
                         unrelated=cosine(question, unrelated), seconds=seconds)
    if result.related <= result.unrelated:
        raise CheckError(f"벡터가 뜻을 담지 못합니다. 질문과의 유사도가 관련 있는 문장 {result.related:.2f}, "
                         f"관련 없는 문장 {result.unrelated:.2f}입니다. 모델과 serve_embedding.sh의 옵션을 확인하세요.")
    return result


def main(argv: list[str] | None = None, *, urlopen=default_urlopen) -> int:
    parser = argparse.ArgumentParser(description="로컬 임베딩 서버(vLLM) 점검")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"기본값 {DEFAULT_BASE_URL}")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"서버의 모델 이름. 기본값 {DEFAULT_MODEL}")
    parser.add_argument("--timeout", type=float, default=60.0, help="요청 하나를 기다리는 최대 시간(초)")
    args = parser.parse_args(argv)

    if not args.base_url.startswith(("http://", "https://")):
        print(f"오류: --base-url은 http://로 시작해야 합니다(지금 값: {args.base_url}).", file=sys.stderr)
        return 1
    try:
        result = check(args.base_url, args.model, urlopen=urlopen, timeout=args.timeout)
    except CheckError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 1
    except HTTPError as error:
        print(f"오류: 서버가 HTTP {error.code}로 답했습니다({args.base_url}). "
              f"~/llm-serving/embedding.log를 확인하세요.", file=sys.stderr)
        return 1
    except (URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        print(f"오류: 서버에 연결할 수 없습니다({args.base_url}: {reason}). "
              f"serve_embedding.sh로 서버를 켰는지, 모델을 다 불러왔는지 확인하세요.", file=sys.stderr)
        return 1

    print(f"OK: {args.model} 응답 {result.seconds:.1f}초, 벡터 길이 {result.dimensions}")
    print(f"비슷한 문장 {result.related:.2f} > 다른 문장 {result.unrelated:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
