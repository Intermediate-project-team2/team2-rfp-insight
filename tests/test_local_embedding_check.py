"""로컬 임베딩 서버 점검 스크립트(scripts/local_models/check_embedding.py) 테스트.

실제 서버나 모델 없이, HTTP 요청을 보내는 함수(urlopen)를 가짜로 바꿔서 확인한다.
벡터는 손으로 계산할 수 있는 짧은 것을 쓴다(실제 모델의 벡터 길이는 1024).
"""

import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError, URLError

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "local_models" / "check_embedding.py"
spec = importlib.util.spec_from_file_location("check_embedding", SCRIPT)
check_embedding = importlib.util.module_from_spec(spec)
sys.modules["check_embedding"] = check_embedding  # dataclass가 자기 모듈을 찾을 수 있게 등록한다
spec.loader.exec_module(check_embedding)

BASE_URL = "http://127.0.0.1:8011/v1"
MODEL = "pixie-rune-v1.5"

# 질문, 관련 있는 문장, 관련 없는 문장의 벡터. 질문과의 유사도는 각각 3/5 = 0.6, 0이다
QUERY, RELATED, UNRELATED = [1.0, 0.0, 0.0], [3.0, 4.0, 0.0], [0.0, 0.0, 2.0]
GOOD = (QUERY, RELATED, UNRELATED)


class FakeResponse(io.BytesIO):
    """urlopen이 돌려주는 응답 대신 쓰는 가짜. with 문으로 쓸 수 있다."""

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def fake_server(models=(MODEL,), vectors=GOOD, fail=None, raw=None, shuffle=False):
    """주소별로 정해 둔 답을 돌려주는 가짜 urlopen. 받은 요청은 requests에 모아 둔다.

    fail: 이 오류를 낸다. raw: JSON 대신 이 글을 그대로 돌려준다.
    shuffle: 벡터를 거꾸로 늘어놓는다. 몇 번째 글의 벡터인지 알려 주는 index는 그대로 맞다.
    """
    requests = []

    def urlopen(request, timeout=None):
        requests.append(request)
        if fail is not None:
            raise fail
        if raw is not None:
            return FakeResponse(raw.encode("utf-8"))
        if request.full_url.endswith("/models"):
            body = {"object": "list", "data": [{"id": name, "object": "model"} for name in models]}
        else:
            data = [{"index": i, "object": "embedding", "embedding": v} for i, v in enumerate(vectors)]
            body = {"object": "list", "model": MODEL, "data": data[::-1] if shuffle else data,
                    "usage": {"prompt_tokens": 45, "total_tokens": 45}}
        return FakeResponse(json.dumps(body, ensure_ascii=False).encode("utf-8"))

    urlopen.requests = requests
    return urlopen


def test_request_sends_plain_text_with_query_prefix():
    payload = check_embedding.build_embedding_request(MODEL)

    assert payload["model"] == MODEL
    question, related, unrelated = payload["input"]
    # 모델 규칙: 질문에만 "query: "를 붙인다. 토큰 번호로 바꾸지 않고 글 그대로 보낸다
    assert question == "query: " + check_embedding.QUESTION
    assert (related, unrelated) == (check_embedding.RELATED, check_embedding.UNRELATED)
    assert payload["encoding_format"] == "float"
    assert "dimensions" not in payload  # 벡터 길이를 줄이지 않는다


def test_check_success():
    urlopen = fake_server()
    result = check_embedding.check(BASE_URL + "/", MODEL, urlopen=urlopen)

    assert [r.full_url for r in urlopen.requests] == [f"{BASE_URL}/models", f"{BASE_URL}/embeddings"]
    assert result.dimensions == 3
    assert result.related == pytest.approx(0.6)
    assert result.unrelated == pytest.approx(0.0)


def test_vectors_are_matched_by_index():
    # 서버가 다른 순서로 돌려줘도 index를 보고 제 글에 맞춘다
    result = check_embedding.check(BASE_URL, MODEL, urlopen=fake_server(shuffle=True))

    assert result.related == pytest.approx(0.6)
    assert result.unrelated == pytest.approx(0.0)


def test_model_name_not_served_lists_real_names():
    # 예: LLM 서버(8010)의 주소를 준 경우. 서버에 있는 이름을 알려 준다
    urlopen = fake_server(models=("qwen3.5-9b",))
    with pytest.raises(check_embedding.CheckError, match="qwen3.5-9b"):
        check_embedding.check(BASE_URL, MODEL, urlopen=urlopen)
    assert len(urlopen.requests) == 1  # 이름이 틀리면 임베딩 요청은 보내지 않는다


@pytest.mark.parametrize(
    ("vectors", "hint"),
    [
        ((QUERY, RELATED), "3개"),
        ((QUERY, RELATED, [0.0, 1.0]), "길이"),
        ((QUERY, RELATED, [0.0, float("nan"), 1.0]), "숫자"),
        ((QUERY, RELATED, [0.0, None, 1.0]), "숫자"),  # JSON에는 NaN이 없어서 null로 보내는 서버가 있다
        ((QUERY, RELATED, None), "숫자"),
        ((QUERY, RELATED, [0.0, 0.0, 0.0]), "0"),
    ],
    ids=["missing", "length", "nan", "null", "no-vector", "zero"],
)
def test_bad_vectors_are_errors(vectors, hint):
    with pytest.raises(check_embedding.CheckError, match=hint):
        check_embedding.check(BASE_URL, MODEL, urlopen=fake_server(vectors=vectors))


@pytest.mark.parametrize("vectors", [(QUERY, UNRELATED, RELATED), (QUERY, RELATED, RELATED)],
                         ids=["closer", "same"])
def test_unrelated_text_closer_is_an_error(vectors):
    # 접속은 되는데 벡터가 엉뚱한 상태를 "성공"이라고 알리지 않는다
    with pytest.raises(check_embedding.CheckError, match="관련 없는 문장"):
        check_embedding.check(BASE_URL, MODEL, urlopen=fake_server(vectors=vectors))


def test_response_without_data_is_an_error():
    urlopen = fake_server(models=(MODEL,))

    def no_vectors(request, timeout=None):
        if request.full_url.endswith("/models"):
            return urlopen(request, timeout)
        return FakeResponse(b'{"object": "list"}')

    with pytest.raises(check_embedding.CheckError, match="OpenAI 형식"):
        check_embedding.check(BASE_URL, MODEL, urlopen=no_vectors)


def test_main_prints_result(capsys):
    code = check_embedding.main([], urlopen=fake_server())
    out = capsys.readouterr().out

    assert code == 0
    assert "OK" in out and MODEL in out
    assert "벡터 길이 3" in out
    assert "0.60" in out and "0.00" in out


@pytest.mark.parametrize(
    ("server", "hint"),
    [
        ({"fail": URLError(ConnectionRefusedError(111, "refused"))}, "서버에 연결할 수 없습니다"),
        ({"fail": HTTPError(BASE_URL, 500, "Internal Server Error", {}, io.BytesIO(b"boom"))}, "HTTP 500"),
        ({"raw": "<html>\n<body>JupyterHub</body>\n</html>"}, "JSON"),
    ],
    ids=["off", "http-500", "html"],
)
def test_main_failures_are_one_line(capsys, server, hint):
    code = check_embedding.main([], urlopen=fake_server(**server))
    captured = capsys.readouterr()

    assert code == 1
    assert captured.out == ""
    assert hint in captured.err
    assert len(captured.err.strip().splitlines()) == 1


def test_main_address_without_http_is_one_line(capsys):
    # http://를 빼고 적는 실수
    code = check_embedding.main(["--base-url", "172.17.0.1:8011/v1"], urlopen=fake_server())
    err = capsys.readouterr().err

    assert code == 1
    assert "http://" in err
    assert len(err.strip().splitlines()) == 1


def test_main_default_url_is_docker_bridge():
    # 기본 주소는 serve_embedding.sh가 여는 주소(VM 안과 VM의 컨테이너에서만 닿는다)
    urlopen = fake_server()
    check_embedding.main([], urlopen=urlopen)
    assert urlopen.requests[0].full_url == "http://172.17.0.1:8011/v1/models"


def test_main_options_change_url_and_model():
    urlopen = fake_server(models=("my-model",))
    code = check_embedding.main(["--base-url", "http://host.docker.internal:8011/v1", "--model", "my-model"],
                                urlopen=urlopen)
    assert code == 0
    assert urlopen.requests[1].full_url == "http://host.docker.internal:8011/v1/embeddings"
    assert json.loads(urlopen.requests[1].data.decode("utf-8"))["model"] == "my-model"


def test_runs_from_standard_input():
    # 컨테이너에는 scripts/가 없어서 `docker compose exec -T api python - < check_embedding.py`로 실행한다.
    # 그래서 옆 파일을 불러오지 않고 이 파일 하나로 돌아야 한다
    result = subprocess.run([sys.executable, "-", "--help"], input=SCRIPT.read_text(encoding="utf-8"),
                            capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"), timeout=30)
    assert result.returncode == 0, result.stderr
    assert "--base-url" in result.stdout


@pytest.mark.parametrize(
    "text",
    ["http://172.17.0.1:8011/v1", "http://host.docker.internal:8011/v1", "check_embedding_ctx_length=False", "query: "],
    ids=["vm-url", "docker-url", "plain-text", "prefix"],
)
def test_guide_tells_how_to_call_the_embedding_server(text):
    # 어기면 오류 없이 검색 결과만 나빠지는 규칙이라, 사용법 문서에서 빠지지 않게 한다
    assert text in (ROOT / "docs" / "local-models.md").read_text(encoding="utf-8")
