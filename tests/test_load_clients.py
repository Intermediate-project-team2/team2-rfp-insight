"""고객사 적재 명령 python -m src load-clients(docs/BACKLOG.md 14단계). RFP_DATABASE_URL이 있을 때만 실행한다."""

import csv
import datetime
from pathlib import Path
from typing import get_args

from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text

from src.agents.tools.notices import Category, Domain
from src.services.client_service import read_clients_csv

# 팀이 공유하는 가상 고객사 5곳. tests/conftest.py의 sample_clients가 적재하는 파일과 같다.
CLIENTS_CSV = Path(__file__).resolve().parents[1] / "data" / "raw" / "clients_profiles.csv"
TABLES = ("clients", "client_qualifications", "client_projects", "client_staff")


def shared_rows() -> list[dict[str, str]]:
    with CLIENTS_CSV.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def changed(tmp_path: Path, change) -> Path:
    """공유 CSV의 행 목록을 change(rows)로 고친 CSV."""
    rows = shared_rows()
    change(rows)
    return write_csv(tmp_path / "clients.csv", rows)


def find(rows: list[dict[str, str]], table: str, client_id: str, name: str = "") -> dict[str, str]:
    return next(r for r in rows if (r["table"], r["client_id"]) == (table, client_id) and name in r["name"])


def stored(database_url: str, table: str, where: str = "true") -> list[dict]:
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            order = "client_id" if table == "clients" else "id"
            rows = connection.execute(text(f"SELECT * FROM {table} WHERE {where} ORDER BY {order}")).mappings().all()
            return [dict(row) for row in rows]
    finally:
        engine.dispose()


def counts(database_url: str) -> dict[str, int]:
    return {table: len(stored(database_url, table)) for table in TABLES}


def test_shared_clients_are_stored_with_typed_values(database_url, load_clients, capsys):
    assert load_clients(CLIENTS_CSV) == 0

    assert capsys.readouterr().out.strip() == "OK: 고객사 5곳 적재 (qualification 13행, project 8행, staff 9행)"
    clients = {row["client_id"]: row for row in stored(database_url, "clients")}
    assert list(clients) == ["C001", "C002", "C003", "C004", "C005"]
    assert clients["C001"] == {
        "client_id": "C001",
        "name": "가람웨어",
        "business": "업무시스템 SI",
        "company_size": "중기업",
        "region": "서울",
        "is_large_group": False,
        "sanctioned_until": None,
        "capabilities": [],
        "preferred_fields": ["행정·업무지원", "연구·과학"],
        "preferred_regions": [],
        "min_budget_krw": 100_000_000,
    }
    assert clients["C003"]["min_budget_krw"] is None
    assert clients["C003"]["preferred_regions"] == ["강원"]
    assert clients["C004"]["capabilities"] == ["자체 .NET 프레임워크"]

    qualifications = stored(database_url, "client_qualifications", "client_id = 'C001'")
    assert [(q["type"], q["code"], q["valid_from"], q["valid_to"]) for q in qualifications] == [
        ("소프트웨어사업자", "1468", None, None),
        ("직접생산확인", "8111159901", None, datetime.date(2025, 6, 30)),
        ("직접생산확인", "8111189901", None, datetime.date(2025, 6, 30)),
    ]
    # 앞자리 0이 있는 코드는 글자로 저장한다.
    assert stored(database_url, "client_qualifications", "client_id = 'C003'")[1]["code"] == "0036"

    [project] = stored(database_url, "client_projects", "client_id = 'C004'")
    assert project["name"] == "ASP.NET·MS-SQL 대학 학생역량시스템"
    assert project["tags"] == ["ASP.NET", "MS-SQL", "대학", "학생역량시스템"]
    assert project["amount_krw"] == 130_000_000
    assert project["share_pct"] == 100
    assert project["contracted_on"] == datetime.date(2022, 5, 1)
    assert project["completed_on"] == datetime.date(2022, 12, 31)
    assert project["is_subcontract"] is False

    first, second = stored(database_url, "client_staff", "client_id = 'C002'")
    assert (first["name"], first["role"], first["grade"], first["joined_on"]) == (
        "윤태호",
        "PM",
        "특급",
        datetime.date(2019, 3, 1),
    )
    assert first["experience"] == [{"field": "ISP", "years": None, "project_cnt": 3}]
    assert first["is_regular"] is True
    assert first["available_from"] is None
    assert second["joined_on"] == datetime.date(2024, 6, 1)


def test_empty_experience_and_unknown_experience_are_kept_apart(database_url, load_clients):
    assert load_clients(CLIENTS_CSV) == 0

    pm, lead = stored(database_url, "client_staff", "client_id = 'C001'")
    # 빈 목록은 경력이 없다는 뜻, null은 프로필에 적지 않았다는 뜻이다.
    assert pm["experience"] == []
    assert lead["experience"] is None


def test_loading_again_does_not_add_rows(database_url, load_clients, capsys):
    assert load_clients(CLIENTS_CSV) == 0
    before = counts(database_url)

    assert load_clients(CLIENTS_CSV) == 0

    assert counts(database_url) == before == {
        "clients": 5,
        "client_qualifications": 13,
        "client_projects": 8,
        "client_staff": 9,
    }


def test_rows_removed_from_the_file_are_removed_from_the_database(tmp_path, database_url, load_clients):
    assert load_clients(CLIENTS_CSV) == 0

    def remove(rows):
        rows[:] = [r for r in rows if r["client_id"] != "C005" and r["name"] != "임소연"]
        find(rows, "project", "C001", "그룹웨어")["amount_krw"] = "500000000"

    assert load_clients(changed(tmp_path, remove)) == 0

    assert [row["client_id"] for row in stored(database_url, "clients")] == ["C001", "C002", "C003", "C004"]
    assert stored(database_url, "client_projects", "client_id = 'C005'") == []
    assert [row["name"] for row in stored(database_url, "client_staff", "client_id = 'C002'")] == ["윤태호"]
    assert stored(database_url, "client_projects", "client_id = 'C001'")[0]["amount_krw"] == 500_000_000


def test_every_wrong_value_is_reported_and_nothing_is_stored(tmp_path, database_url, load_clients, capsys):
    assert load_clients(CLIENTS_CSV) == 0
    before = counts(database_url)
    capsys.readouterr()

    def break_rows(rows):
        find(rows, "client", "C001")["company_size"] = "medium"
        find(rows, "client", "C002")["region"] = "서울특별시"
        find(rows, "client", "C003")["name"] = ""
        find(rows, "qualification", "C001")["valid_to"] = "2025/06/30"
        find(rows, "project", "C001", "그룹웨어")["amount_krw"] = "4.2억"
        find(rows, "project", "C005", "BIM")["is_subcontract"] = "아니오"
        find(rows, "staff", "C002", "윤태호")["grade"] = "senior"
        find(rows, "staff", "C002", "임소연")["experience"] = '[{"field": "ISP", "years": "3년"}]'
        find(rows, "staff", "C005")["experience"] = "ISP 3건"
        # 올바른 행도 저장되지 않아야 한다.
        find(rows, "client", "C004")["business"] = "바뀐 사업"

    assert load_clients(changed(tmp_path, break_rows)) == 1

    errors = capsys.readouterr().err
    assert "FAIL: CSV에 틀린 곳이 9개 있어 적재하지 않았습니다." in errors
    for expected in (
        "(client C001): company_size, 소기업, 중기업, 중견기업, 대기업 중 하나가 아닙니다 (medium)",
        "(client C002): region, 서울, 부산",
        "(client C003): name, 값이 없습니다",
        "(qualification C001): valid_to, YYYY-MM-DD 형식의 날짜가 아닙니다 (2025/06/30)",
        "(project C001): amount_krw, 1 이상의 정수가 아닙니다 (4.2억)",
        "(project C005): is_subcontract, true 또는 false가 아닙니다 (아니오)",
        "(staff C002): grade, 초급, 중급, 고급, 특급 중 하나가 아닙니다 (senior)",
        "(staff C002): experience, 형식이 다릅니다. 0.years",
        "(staff C005): experience, JSON 형식이 아닙니다 (ISP 3건)",
    ):
        assert expected in errors
    assert counts(database_url) == before
    assert stored(database_url, "clients", "client_id = 'C004'")[0]["business"] == "대학 학사시스템"


def test_rows_that_do_not_fit_together_are_reported(tmp_path, load_clients, capsys):
    def break_rows(rows):
        find(rows, "project", "C001", "그룹웨어")["table"] = "contract"
        find(rows, "project", "C002", "ISMP")["client_id"] = "C009"
        find(rows, "staff", "C003", "강민재")["client_id"] = "c003"
        # 한 칸 밀려 다른 테이블의 열에 값이 들어간 행
        find(rows, "staff", "C004", "문가은")["amount_krw"] = "100"
        rows.append({**find(rows, "client", "C005"), "client_id": "C006"})
        rows.append({**find(rows, "client", "C004"), "name": "새 고객사"})
        rows.append({**find(rows, "client", "C004"), "client_id": "c7", "name": "형식이 틀린 고객사"})

    assert load_clients(changed(tmp_path, break_rows)) == 1

    errors = capsys.readouterr().err
    for expected in (
        "(contract C001): table, client, qualification, project, staff 중 하나가 아닙니다 (contract)",
        "(project C009): client_id, 이 파일의 client 행에 없는 고객사입니다 (C009)",
        "(staff c003): client_id, 이 파일의 client 행에 없는 고객사입니다 (c003)",
        "(staff C004): amount_krw, staff 행에 쓰지 않는 열에 값이 있습니다 (100)",
        "(client C006): name, 파일에 두 번 이상 있습니다 (마루데이터)",
        "(client C004): client_id, 파일에 두 번 이상 있습니다 (C004)",
        "(client c7): client_id, C001과 같은 형식이 아닙니다 (c7)",
    ):
        assert expected in errors


def test_missing_column_is_reported(tmp_path, load_clients, capsys):
    rows = [{key: value for key, value in row.items() if key not in ("grade", "valid_to")} for row in shared_rows()]

    assert load_clients(write_csv(tmp_path / "clients.csv", rows)) == 1

    assert "필요한 열이 없습니다: grade, valid_to" in capsys.readouterr().err


def test_file_without_clients_is_reported(tmp_path, load_clients, capsys):
    rows = [row for row in shared_rows() if row["table"] != "client"][:1]

    assert load_clients(write_csv(tmp_path / "clients.csv", rows)) == 1

    assert "고객사(table이 client인 행)가 한 건도 없습니다." in capsys.readouterr().err


def test_missing_file_is_reported(tmp_path, load_clients, capsys):
    assert load_clients(tmp_path / "none.csv") == 1

    assert "FAIL: CSV 파일을 읽을 수 없습니다" in capsys.readouterr().err


def test_preferred_fields_of_shared_clients_are_values_of_notices():
    # select_rfp_with_metadata의 domain, category 인자로 그대로 쓰는 값이라 글자가 같아야 한다.
    allowed = {*get_args(Domain), *get_args(Category)}

    for client in read_clients_csv(CLIENTS_CSV):
        assert set(client["preferred_fields"]) <= allowed, client["client_id"]
