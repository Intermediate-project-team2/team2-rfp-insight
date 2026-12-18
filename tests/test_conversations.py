"""conversation 생성(docs/BACKLOG.md 2단계 TC-AUTH-05). RFP_DATABASE_URL이 있을 때만 실행한다."""

import re

from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text


def test_each_request_creates_a_new_conversation_of_the_consultant(logged_in_client, consultant_id, database_url):
    first = logged_in_client.post("/api/conversations")
    second = logged_in_client.post("/api/conversations")

    assert first.status_code == second.status_code == 201
    ids = [first.json()["conversation_id"], second.json()["conversation_id"]]
    assert all(re.fullmatch(r"c_[1-9][0-9]*", value) for value in ids)
    assert ids[0] != ids[1]

    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text("SELECT id, consultant_id FROM conversations ORDER BY id")).all()
    finally:
        engine.dispose()
    assert [(f"c_{row.id}", row.consultant_id) for row in rows] == [(ids[0], consultant_id), (ids[1], consultant_id)]
