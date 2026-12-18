"""login, logout, 내 정보(docs/BACKLOG.md 2단계 TC-AUTH). login 확인 외에는 RFP_DATABASE_URL이 있을 때만 실행한다."""

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text

from src.main import create_app
from src.services.auth_service import InvalidPasswordError
LOGIN = {"email": "consultant1@example.com", "password": "demo-password"}

CONSULTANT = {"consultant_id": 1, "name": "김입찰", "email": "consultant1@example.com"}
INVALID_CREDENTIALS = {"code": "INVALID_CREDENTIALS", "message": "이메일 또는 비밀번호가 올바르지 않습니다."}
NOT_AUTHENTICATED = {"code": "NOT_AUTHENTICATED", "message": "로그인이 필요합니다."}
DAY_SECONDS = 24 * 60 * 60


def login_days_ago(client: TestClient, days: int, monkeypatch) -> None:
    """서버가 days일 전에 발급한 cookie를 받는다."""
    original = TimestampSigner.get_timestamp
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda self: original(self) - days * DAY_SECONDS)
    assert client.post("/api/auth/login", json=LOGIN).status_code == 200
    monkeypatch.setattr(TimestampSigner, "get_timestamp", original)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/auth/me"),
        ("POST", "/api/auth/logout"),
        ("POST", "/api/conversations"),
        ("GET", "/api/conversations"),
        ("POST", "/api/conversations/c_7/messages"),
        ("GET", "/api/conversations/c_7/messages"),
        ("GET", "/api/documents/R023/raw"),
        ("GET", "/api/documents/R023/metadata"),
        ("GET", "/api/documents/R023/summary"),
    ],
)
def test_endpoints_need_session_cookie(method, path):
    # TC-AUTH-04 4번. 아직 mock인 endpoint도 login을 확인한다.
    response = TestClient(create_app()).request(method, path, json={"content": "안녕"})
    assert response.status_code == 401
    assert response.json() == NOT_AUTHENTICATED


def test_login_returns_consultant_and_session_cookie(app_client, consultant_id):
    # TC-AUTH-01
    response = app_client.post("/api/auth/login", json=LOGIN)
    assert response.status_code == 200
    assert response.json() == CONSULTANT
    attributes = response.headers["set-cookie"].split("; ")
    assert attributes[0].startswith("session=")
    assert {"HttpOnly", "SameSite=lax", "Path=/", "Max-Age=604800"} <= set(attributes)

    me = app_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == CONSULTANT


def test_login_ignores_email_case_and_spaces(app_client, consultant_id):
    response = app_client.post(
        "/api/auth/login", json={"email": "  Consultant1@Example.COM ", "password": LOGIN["password"]}
    )
    assert response.status_code == 200
    assert response.json() == CONSULTANT


@pytest.mark.parametrize(
    "body",
    [
        {"email": LOGIN["email"], "password": "wrong-password"},
        {"email": "nobody@example.com", "password": LOGIN["password"]},
    ],
)
def test_wrong_password_and_unknown_email_get_same_response(app_client, consultant_id, body):
    # TC-AUTH-02
    response = app_client.post("/api/auth/login", json=body)
    assert response.status_code == 401
    assert response.json() == INVALID_CREDENTIALS
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(
    "body",
    [
        {"email": "", "password": LOGIN["password"]},
        {"email": LOGIN["email"], "password": ""},
        {"email": LOGIN["email"]},
    ],
)
def test_empty_email_or_password_is_rejected(app_client, body):
    # TC-AUTH-03
    response = app_client.post("/api/auth/login", json=body)
    assert response.status_code == 422
    assert response.json() == {"code": "INVALID_INPUT", "message": "이메일과 비밀번호를 입력해 주세요."}


def test_tampered_cookie_is_rejected(logged_in_client):
    # TC-AUTH-04 2번. 서명은 그대로 두고 내용만 {"id": 2}로 바꾼다.
    payload, timestamp, signature = logged_in_client.cookies["session"].split(".")
    assert payload == "eyJpZCI6MX0"  # {"id":1}
    logged_in_client.cookies.clear()
    logged_in_client.cookies.set("session", f"eyJpZCI6Mn0.{timestamp}.{signature}")
    response = logged_in_client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json() == NOT_AUTHENTICATED


def test_cookie_is_rejected_after_seven_days(app_client, consultant_id, monkeypatch):
    # TC-AUTH-04 3번
    login_days_ago(app_client, 8, monkeypatch)
    response = app_client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json() == NOT_AUTHENTICATED


def test_cookie_is_accepted_within_seven_days(app_client, consultant_id, monkeypatch):
    login_days_ago(app_client, 6, monkeypatch)
    assert app_client.get("/api/auth/me").status_code == 200


def test_logout_deletes_cookie(logged_in_client):
    # TC-AUTH-06
    response = logged_in_client.post("/api/auth/logout")
    assert response.status_code == 204
    assert response.content == b""
    assert "Max-Age=0" in response.headers["set-cookie"].split("; ")

    me = logged_in_client.get("/api/auth/me")
    assert me.status_code == 401
    assert me.json() == NOT_AUTHENTICATED


def test_password_is_stored_as_hash(consultant_id, database_url):
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            stored = connection.execute(text("SELECT password_hash FROM consultants")).scalar_one()
    finally:
        engine.dispose()
    assert LOGIN["password"] not in stored
    assert stored.startswith("$argon2id$")


def test_service_rejects_short_password_from_any_caller(app_client, register):
    # CLI가 아닌 곳에서 service를 불러도 같은 규칙이 적용된다.
    with pytest.raises(InvalidPasswordError, match="8자"):
        register("consultant1@example.com", "김입찰", "1234567")
    assert register("consultant1@example.com", "김입찰", "12345678") == 1
