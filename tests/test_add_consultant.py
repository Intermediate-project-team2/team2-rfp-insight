"""계정 등록 명령 python -m src add-consultant(docs/BACKLOG.md 2단계). RFP_DATABASE_URL이 있을 때만 실행한다."""

import io

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text

from src.__main__ import main
from src.main import create_app

PASSWORD = "demo-password"


def add(monkeypatch, email: str, password: str = PASSWORD) -> int:
    # 화면 없이 실행하면 password를 표준 입력 한 줄에서 읽는다.
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{password}\n"))
    return main(["add-consultant", "--email", email, "--name", "김입찰"])


def consultant_count(database_url: str) -> int:
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT count(*) FROM consultants")).scalar_one()
    finally:
        engine.dispose()


def test_registered_account_can_log_in(database_url, monkeypatch, capsys):
    # 서버를 켠 적 없는 DB에서도 테이블을 만든 뒤 등록한다.
    assert add(monkeypatch, " Consultant1@Example.com ") == 0
    output = capsys.readouterr()
    assert "consultant1@example.com" in output.out
    assert PASSWORD not in output.out + output.err

    with TestClient(create_app()) as client:
        response = client.post("/api/auth/login", json={"email": "consultant1@example.com", "password": PASSWORD})
    assert response.status_code == 200
    assert response.json()["name"] == "김입찰"


def test_same_email_cannot_be_registered_twice(database_url, monkeypatch, capsys):
    assert add(monkeypatch, "consultant1@example.com") == 0
    assert add(monkeypatch, "CONSULTANT1@example.com", "other-password") == 1
    output = capsys.readouterr()
    assert "이미 등록된 email" in output.err
    assert "other-password" not in output.out + output.err
    assert consultant_count(database_url) == 1


def test_short_password_is_rejected(app_client, database_url, monkeypatch, capsys):
    assert add(monkeypatch, "consultant1@example.com", "short") == 1
    assert "8자" in capsys.readouterr().err
    assert consultant_count(database_url) == 0
