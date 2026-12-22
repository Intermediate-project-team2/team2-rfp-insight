"""uvicorn의 접속 log. compose의 healthcheck가 성공한 기록만 빼고 나머지 요청은 모두 남긴다."""

import logging
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
import yaml
from fastapi import Request
from fastapi.responses import JSONResponse

COMPOSE_FILE = Path(__file__).resolve().parents[1] / "compose.yaml"
# 이 header를 보내면 앱에 닿기 전에 503으로 답한다. 실패한 healthcheck를 만들 때 쓴다.
FAIL_HEADER = "x-test-fail"


def compose_healthcheck_path() -> str:
    """compose.yaml의 api healthcheck가 부르는 path와 query."""
    compose = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    command = " ".join(compose["services"]["api"]["healthcheck"]["test"])
    return re.search(r"http://localhost:8080(/[^'\"]*)", command).group(1)


class AccessLog(logging.Handler):
    """uvicorn이 남긴 접속 log에서 client 주소를 뺀 부분. 예: '"GET /api/health HTTP/1.1" 200'"""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage().split(" - ", 1)[1])


@pytest.fixture
def server(database_url, mock_app_factory) -> Iterator[tuple[str, list[str]]]:
    """Dockerfile처럼 uvicorn의 기본 log 설정으로 실행한 서버의 주소와 접속 log."""
    app = mock_app_factory()

    @app.middleware("http")
    async def fail_when_asked(request: Request, call_next):
        if request.headers.get(FAIL_HEADER):
            return JSONResponse({"code": "INTERNAL_ERROR"}, status_code=503)
        return await call_next(request)

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    # uvicorn은 Config를 만들 때 자기 logger를 설정하므로 handler는 그 뒤에 붙인다.
    server = uvicorn.Server(uvicorn.Config(app))
    access_log = AccessLog()
    logging.getLogger("uvicorn.access").addHandler(access_log)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]})
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("uvicorn 서버가 시작하지 않았습니다.")
            time.sleep(0.05)
        yield f"http://127.0.0.1:{listener.getsockname()[1]}", access_log.lines
    finally:
        server.should_exit = True
        thread.join(10)
        logging.getLogger("uvicorn.access").removeHandler(access_log)
        listener.close()


def test_only_successful_compose_healthcheck_is_left_out(server):
    url, lines = server
    healthcheck = compose_healthcheck_path()

    assert httpx.get(url + healthcheck).status_code == 200
    assert httpx.get(url + "/api/health").status_code == 200
    assert httpx.get(url + healthcheck, headers={FAIL_HEADER: "1"}).status_code == 503
    assert httpx.get(url + "/api/auth/me").status_code == 401

    assert lines == [
        '"GET /api/health HTTP/1.1" 200',
        f'"GET {healthcheck} HTTP/1.1" 503',
        '"GET /api/auth/me HTTP/1.1" 401',
    ]
