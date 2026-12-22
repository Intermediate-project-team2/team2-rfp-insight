"""FastAPI 실행 기반(docs/BACKLOG.md 1단계). DB 없이 실행한다."""

import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from src.config import PROJECT_ROOT, ConfigurationError, load_settings
from src.main import create_app

SECRET = "example-secret-value"
# fixture가 PROJECT_ROOT를 바꾸기 전의 저장소 경로로 잡아 둔다.
BASELINE_CONFIG = PROJECT_ROOT / "configs" / "01-baseline.toml"


class Echo(BaseModel):
    content: str


@pytest.fixture
def client():
    app = create_app()

    @app.post("/api/test/echo")
    async def echo(body: Echo) -> Echo:
        return body

    @app.get("/api/test/crash")
    async def crash() -> None:
        raise RuntimeError(SECRET)

    # with를 쓰지 않으면 시작 과정(DB 연결)을 건너뛴다.
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def no_settings(tmp_path, monkeypatch):
    """개발자의 환경변수와 .env에 영향받지 않게 한다. 설정 파일은 저장소의 baseline을 쓴다."""
    monkeypatch.setattr("src.config.PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("RFP_DATABASE_URL", raising=False)
    monkeypatch.delenv("RFP_MAX_QUESTION_LENGTH", raising=False)
    monkeypatch.setenv("RFP_CONFIG_FILE", str(BASELINE_CONFIG))


def test_health_returns_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(("method", "path"), [("GET", "/api/none"), ("DELETE", "/api/health")])
def test_unknown_path_or_method_returns_not_found(client, method, path):
    response = client.request(method, path)
    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "요청한 대상을 찾을 수 없습니다."}


@pytest.mark.parametrize("body", [b"{}", b"not json", b"\xff"])
def test_invalid_input_returns_invalid_input(client, body):
    response = client.post(
        "/api/test/echo", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json() == {"code": "INVALID_INPUT", "message": "요청 값이 올바르지 않습니다."}


def test_unhandled_exception_hides_details(client):
    response = client.get("/api/test/crash")
    assert response.status_code == 500
    assert response.json() == {
        "code": "INTERNAL_ERROR",
        "message": "서버에 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요.",
    }


def test_server_does_not_start_without_database_url(no_settings):
    with pytest.raises(ConfigurationError, match="RFP_DATABASE_URL"):
        with TestClient(create_app()):
            pass


def test_settings_do_not_show_database_url(no_settings, monkeypatch):
    monkeypatch.setenv("RFP_DATABASE_URL", f"postgresql+psycopg://rfp:{SECRET}@localhost/rfp")
    settings = load_settings()
    assert SECRET in settings.database_url
    assert SECRET not in repr(settings)


def test_environment_check_works_without_database_url(no_settings):
    assert load_settings().database_url is None


def test_log_level_is_applied_when_server_starts(no_settings, monkeypatch):
    # uvicorn으로 실행할 때처럼 root logger에 handler가 없는 상태로 만든다.
    monkeypatch.setattr(logging.root, "handlers", [])
    monkeypatch.setattr(logging.root, "level", logging.WARNING)
    monkeypatch.setenv("RFP_LOG_LEVEL", "DEBUG")
    with pytest.raises(ConfigurationError, match="RFP_DATABASE_URL"):
        with TestClient(create_app()):
            pass
    assert logging.root.level == logging.DEBUG


def test_server_does_not_start_with_wrong_config_file(no_settings, tmp_path, monkeypatch):
    config_file = tmp_path / "wrong.toml"
    config_file.write_text("[retrieval]\ntop_k = 0\n", encoding="utf-8")
    monkeypatch.setenv("RFP_CONFIG_FILE", str(config_file))
    with pytest.raises(ConfigurationError, match="retrieval.top_k"):
        with TestClient(create_app()):
            pass


def test_server_does_not_start_without_data_dir(no_settings, monkeypatch):
    monkeypatch.setenv("RFP_DATABASE_URL", "postgresql+psycopg://rfp:rfp@localhost:1/rfp_insight")
    monkeypatch.setenv("RFP_DATA_DIR", "missing")
    with pytest.raises(ConfigurationError, match="RFP_DATA_DIR"):
        with TestClient(create_app()):
            pass


@pytest.mark.parametrize("secret", [None, "too-short-secret"])
def test_server_does_not_start_without_long_session_secret(no_settings, tmp_path, monkeypatch, secret):
    monkeypatch.setenv("RFP_DATABASE_URL", "postgresql+psycopg://rfp:rfp@localhost:1/rfp_insight")
    monkeypatch.setenv("RFP_DATA_DIR", str(tmp_path))
    if secret is None:
        monkeypatch.delenv("RFP_SESSION_SECRET")
    else:
        monkeypatch.setenv("RFP_SESSION_SECRET", secret)
    with pytest.raises(ConfigurationError, match="RFP_SESSION_SECRET"):
        with TestClient(create_app()):
            pass


def test_settings_do_not_show_session_secret(no_settings, monkeypatch):
    monkeypatch.setenv("RFP_SESSION_SECRET", SECRET * 3)
    settings = load_settings()
    assert settings.session_secret == SECRET * 3
    assert SECRET not in repr(settings)


def test_max_question_length_defaults_to_4000(no_settings):
    assert load_settings().max_question_length == 4000


def test_max_question_length_is_read_from_environment(no_settings, monkeypatch):
    monkeypatch.setenv("RFP_MAX_QUESTION_LENGTH", "12000")
    assert load_settings().max_question_length == 12000


@pytest.mark.parametrize("value", ["0", "-1", "4000.5", "4,000", "many", "４０００"])
def test_max_question_length_must_be_a_positive_integer(no_settings, monkeypatch, value):
    monkeypatch.setenv("RFP_MAX_QUESTION_LENGTH", value)
    with pytest.raises(ConfigurationError, match="RFP_MAX_QUESTION_LENGTH"):
        load_settings()
