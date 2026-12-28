"""고객사를 찾고 프로필을 조회하는 도구(src/agents/tools/clients.py). RFP_DATABASE_URL이 있을 때만 실행한다."""

import csv
import json
import re
from datetime import date
from pathlib import Path

import pytest

from src.agents.tools.clients import build_client_tools, row_source_id

CLIENTS_CSV = Path(__file__).resolve().parents[1] / "data" / "raw" / "clients_profiles.csv"
MIN_NAME_SIMILARITY = 0.6
# 노션의 평가 세트 예시 기준일. 이날에는 나루컨설팅의 직접생산확인(~2024-12-31)이 끝나 있다.
TODAY = date(2025, 2, 12)
DEVELOPMENT, MAINTENANCE, SUPPORT = "8111159901", "8111189901", "8111229901"


@pytest.fixture
def call(sample_clients, with_sessions):
    """도구를 이름으로 불러 (LLM이 받는 내용, 출처 목록)을 돌려주는 함수."""

    def call(tool_name: str, /, **args):
        # 도구에 name 인자가 있어서 도구 이름은 위치 인자로만 받는다.
        async def work(session_factory):
            built = build_client_tools(session_factory, MIN_NAME_SIMILARITY, today=lambda: TODAY)
            tools = {tool.name: tool for tool in built}
            return await tools[tool_name].ainvoke({"type": "tool_call", "name": tool_name, "args": args, "id": "call_1"})

        message = with_sessions(work)
        return json.loads(message.content), message.artifact

    return call


@pytest.fixture
def search(call):
    """select_clients_with_profile을 불러 (찾은 client_id 목록, 내용, 출처 목록)을 돌려주는 함수."""

    def search(**args):
        content, sources = call("select_clients_with_profile", **args)
        return [client["client_id"] for client in content["clients"]], content, sources

    return search


def by_id(sources: list[dict]) -> dict[str, dict]:
    return {source["source_id"]: source for source in sources}


def row_id(sources: list[dict], client_id: str, field: str, word: str) -> str:
    """그 고객사의 field 출처 중 글에 word가 들어 있는 하나의 source_id."""
    [found] = [s for s in sources if (s["client_id"], s["field"]) == (client_id, field) and word in s["text"]]
    return found["source_id"]


def without_source_id(rows: list[dict]) -> list[dict]:
    return [{key: value for key, value in row.items() if key != "source_id"} for row in rows]


# select_profile_with_client_ids


def test_profile_gives_every_value_with_a_source_for_each_row(call):
    content, sources = call("select_profile_with_client_ids", client_ids=["C001"])

    [client] = content["clients"]
    assert content["not_found"] == []
    assert {key: value for key, value in client.items() if key not in ("qualifications", "projects", "staff")} == {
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
        "source_id": "C001",
    }
    assert without_source_id(client["qualifications"]) == [
        {"type": "소프트웨어사업자", "code": "1468", "valid_from": None, "valid_to": None},
        {"type": "직접생산확인", "code": DEVELOPMENT, "valid_from": None, "valid_to": "2025-06-30"},
        {"type": "직접생산확인", "code": MAINTENANCE, "valid_from": None, "valid_to": "2025-06-30"},
    ]
    assert without_source_id(client["projects"])[0] == {
        "name": "그룹웨어 구축",
        "tags": ["그룹웨어"],
        "amount_krw": 420_000_000,
        "share_pct": 100,
        "contracted_on": None,
        "completed_on": "2023-06-30",
        "is_subcontract": False,
    }
    assert without_source_id(client["staff"]) == [
        {
            "name": "한도윤",
            "role": "PM",
            "grade": "고급",
            "joined_on": "2020-03-01",
            "is_regular": True,
            "experience": [],
            "available_from": None,
        },
        {
            "name": "서지안",
            "role": "개발 리드",
            "grade": "고급",
            "joined_on": None,
            "is_regular": True,
            "experience": None,
            "available_from": None,
        },
    ]
    # 출처는 회사 기본값 하나와 하위 행마다 하나다. LLM이 받는 source_id와 순서까지 같다.
    rows = [row for field in ("qualifications", "projects", "staff") for row in client[field]]
    assert [source["source_id"] for source in sources] == ["C001", *(row["source_id"] for row in rows)]
    assert [source["field"] for source in sources] == ["clients", *["qualifications"] * 3, *["projects"] * 2, *["staff"] * 2]
    assert len(by_id(sources)) == 8


def test_source_id_of_a_row_is_made_from_what_the_row_says(call):
    _, sources = call("select_profile_with_client_ids", client_ids=["C001", "C002"])

    # 순서나 DB의 id가 아니라 그 행의 글(quote)로 만든다. 글이 같으면 언제 조회해도 같은 source_id다.
    for source in sources:
        if source["field"] != "clients":
            assert source["source_id"] == row_source_id(source["client_id"], source["field"], source["text"])
            assert re.fullmatch(r"C\d{3}:(qualifications|projects|staff):[0-9a-f]{8}", source["source_id"])
    assert len(by_id(sources)) == len(sources)


def test_source_id_never_points_at_another_row_after_the_profiles_are_loaded_again(call, load_clients, tmp_path):
    _, before = call("select_profile_with_client_ids", client_ids=["C001"])
    groupware = row_id(before, "C001", "projects", "그룹웨어 구축")
    integrated = row_id(before, "C001", "projects", "통합정보시스템 구축")

    # 가람웨어의 실적 앞에 새 실적을 끼워 넣고, 통합정보시스템 실적의 금액을 고쳐 다시 적재한다.
    with CLIENTS_CSV.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    first = next(i for i, row in enumerate(rows) if (row["table"], row["client_id"]) == ("project", "C001"))
    rows.insert(first, {**rows[first], "name": "전자결재 구축", "tags": "전자결재", "amount_krw": "150000000"})
    next(row for row in rows if row["name"] == "통합정보시스템 구축")["amount_krw"] = "330000000"
    path = tmp_path / "clients.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert load_clients(path) == 0

    _, after = call("select_profile_with_client_ids", client_ids=["C001"])
    # 같은 source_id는 다시 적재한 뒤에도 같은 글이다. 예전 도구 결과를 보고 인용해도 다른 행이 나오지 않는다.
    for source_id in set(by_id(before)) & set(by_id(after)):
        assert by_id(after)[source_id]["text"] == by_id(before)[source_id]["text"]
    # 바뀌지 않은 행은 자리가 밀려도 source_id가 그대로다.
    assert row_id(after, "C001", "projects", "그룹웨어 구축") == groupware
    # 새 행과 내용이 바뀐 행은 새 source_id를 받는다.
    assert row_id(after, "C001", "projects", "전자결재 구축") not in by_id(before)
    assert row_id(after, "C001", "projects", "통합정보시스템 구축") != integrated
    assert integrated not in by_id(after)


def test_source_of_a_profile_row_points_at_the_client_not_a_document(call):
    _, sources = call("select_profile_with_client_ids", client_ids=["C001", "C002"])

    groupware = row_id(sources, "C001", "projects", "그룹웨어 구축")
    assert by_id(sources)[groupware] == {
        "source_id": groupware,
        "doc_id": None,
        "title": "가람웨어",
        "page": None,
        "text": "실적: 그룹웨어 구축, 분류: 그룹웨어, 계약 금액(원): 420,000,000, 지분율(%): 100, 완료일: 2023-06-30, 하도급: 아니오",
        "quote_is_text": True,
        "client_id": "C001",
        "field": "projects",
    }
    company = by_id(sources)["C001"]
    assert (company["client_id"], company["field"], company["title"]) == ("C001", "clients", "가람웨어")
    assert company["text"] == (
        "고객사 번호: C001, 고객사: 가람웨어, 주력 사업: 업무시스템 SI, 기업 규모: 중기업, 본점 소재지: 서울, "
        "상호출자제한기업집단 소속: 아니오, 부정당 제재 종료일: 제재 없음, 선호 분야: 행정·업무지원, 연구·과학, "
        "선호 최소 예산(원): 100,000,000"
    )
    development = row_id(sources, "C001", "qualifications", DEVELOPMENT)
    assert by_id(sources)[development]["text"] == f"자격: 직접생산확인, 코드: {DEVELOPMENT}, 유효 종료일: 2025-06-30"
    assert by_id(sources)[row_id(sources, "C002", "staff", "윤태호")]["text"] == (
        '이름: 윤태호, 역할: PM, 기술등급: 특급, 입사일: 2019-03-01, 정규직: 예, '
        '경력: [{"field": "ISP", "years": null, "project_cnt": 3}], 투입 가능일: 제약 없음'
    )
    # 경력이 없는 것(빈 목록)은 적고, 적혀 있지 않은 것(null)은 뺀다.
    assert "경력: 없음" in by_id(sources)[row_id(sources, "C001", "staff", "한도윤")]["text"]
    assert "경력" not in by_id(sources)[row_id(sources, "C001", "staff", "서지안")]["text"]


def test_profile_reports_unknown_client_ids(call):
    content, sources = call("select_profile_with_client_ids", client_ids=["C005", "C999"])

    assert [client["client_id"] for client in content["clients"]] == ["C005"]
    assert content["not_found"] == ["C999"]
    assert {source["client_id"] for source in sources} == {"C005"}


# select_clients_with_profile


def test_search_without_conditions_lists_every_client(search):
    found, content, sources = search()

    assert found == ["C001", "C002", "C003", "C004", "C005"]
    assert content["total"] == 5
    assert content["as_of_date"] == "2025-02-12"
    assert content["clients"][0]["matched"] == {}
    assert "qualifications" not in content["clients"][0]
    assert list(by_id(sources)) == found


def test_search_finds_client_by_a_similar_name(search):
    found, content, _ = search(name="가람 웨어")

    assert found == ["C001"]
    assert content["clients"][0]["name_similarity"] == 1.0
    assert search(name="한빛소프트")[0] == []


def test_search_by_company_values(search):
    assert search(company_size="중기업")[0] == ["C001", "C005"]
    assert search(region="강원")[0] == ["C003"]
    assert search(company_size="소기업", region="서울")[0] == ["C002"]
    assert search(is_large_group=True)[0] == []
    assert search(not_sanctioned=True)[0] == ["C001", "C002", "C003", "C004", "C005"]


def test_search_by_qualification_counts_only_those_valid_on_the_date(search, call):
    # R017, R052: 정보시스템개발서비스 직접생산확인. 나루컨설팅(C002)은 2024-12-31에 끝났다.
    found, content, sources = search(qualification_codes=[DEVELOPMENT])
    # 검색 결과와 상세 조회에서 같은 행은 source_id가 같다.
    _, profile = call("select_profile_with_client_ids", client_ids=["C001"])
    development = row_id(profile, "C001", "qualifications", DEVELOPMENT)
    software = row_id(profile, "C001", "qualifications", "소프트웨어사업자")

    assert found == ["C001", "C004", "C005"]
    assert content["clients"][0]["matched"] == {
        "qualifications": [
            {
                "type": "직접생산확인",
                "code": DEVELOPMENT,
                "valid_from": None,
                "valid_to": "2025-06-30",
                "source_id": development,
            }
        ]
    }
    assert set(by_id(sources)) >= {"C001", development}
    assert software not in by_id(sources)
    assert search(qualification_codes=[DEVELOPMENT], as_of_date="2024-12-31")[0] == ["C001", "C002", "C004", "C005"]
    assert search(qualification_codes=[DEVELOPMENT], as_of_date="2026-03-01")[0] == []


def test_search_by_several_qualification_codes_needs_all_of_them(search):
    # R010: 유지관리와 SW유지지원 직접생산확인이 모두 필요하다.
    found, content, _ = search(qualification_codes=[MAINTENANCE, SUPPORT])

    assert found == ["C004"]
    assert [row["code"] for row in content["clients"][0]["matched"]["qualifications"]] == [MAINTENANCE, SUPPORT]


def test_search_by_qualification_type(search):
    assert search(qualification_type="정보통신공사업")[0] == ["C003"]
    assert search(qualification_type="소프트웨어사업자")[0] == ["C001", "C002", "C003", "C004", "C005"]
    assert search(qualification_type="직접생산확인")[0] == ["C001", "C004", "C005"]
    assert search(qualification_type="정보통신공사업", qualification_codes=[DEVELOPMENT])[0] == []


def test_search_by_project_needs_one_project_that_meets_every_condition(search):
    # R025: 단일 5억 원 이상 그룹웨어 구축 실적. 가람웨어(C001)의 그룹웨어 실적은 4.2억이다.
    found, content, sources = search(project_tags=["그룹웨어"], project_min_amount_krw=500_000_000)

    assert found == ["C005"]
    [project] = content["clients"][0]["matched"]["projects"]
    assert (project["name"], project["amount_krw"]) == ("그룹웨어 구축", 720_000_000)
    assert project["source_id"] == row_id(sources, "C005", "projects", "그룹웨어 구축")
    assert by_id(sources)[project["source_id"]]["field"] == "projects"
    assert search(project_tags=["그룹웨어"])[0] == ["C001", "C005"]
    # 가람웨어는 3억 이상 실적(통합정보시스템)과 그룹웨어 실적이 따로 있지만, 5억 이상은 없다.
    assert search(project_min_amount_krw=500_000_000)[0] == ["C005"]


def test_search_by_project_tags_matches_any_tag_in_name_or_tags(search):
    # R018: 디지털트윈 또는 BIM 실적
    found, content, _ = search(project_tags=["디지털 트윈", "bim"])

    assert found == ["C002", "C005"]
    assert [row["name"] for row in content["clients"][0]["matched"]["projects"]] == ["디지털트윈 ISP"]
    # R100: ASP.NET 대학 실적 1억 원 이상
    assert search(project_tags=["ASP.NET"], project_min_amount_krw=100_000_000)[0] == ["C004"]
    assert search(project_tags=["블록체인"])[0] == []


def test_search_by_project_completion_and_subcontract(search):
    assert search(project_completed_from="2023-10-01")[0] == ["C001", "C005"]
    assert search(project_completed_to="2022-12-31")[0] == ["C004"]
    assert search(project_tags=["ISMP"], exclude_subcontract=True)[0] == ["C002"]


def test_search_by_staff_needs_one_person_who_meets_every_condition(search):
    # R018: PM의 재직 6개월 이상. 기준일 2024-11-01에 임소연(2024-06-01 입사)은 5개월이다.
    found, content, _ = search(name="나루컨설팅", staff_role="PM", staff_min_tenure_months=6, as_of_date="2024-11-01")

    assert found == ["C002"]
    assert [row["name"] for row in content["clients"][0]["matched"]["staff"]] == ["윤태호"]
    found, content, _ = search(name="나루컨설팅", staff_role="PM", staff_min_tenure_months=6, as_of_date="2024-12-01")
    assert [row["name"] for row in content["clients"][0]["matched"]["staff"]] == ["윤태호", "임소연"]


def test_search_by_staff_grade_means_that_grade_or_higher(search):
    assert search(staff_role="PM", staff_min_grade="특급")[0] == ["C002", "C005"]
    assert search(staff_role="pm", staff_min_grade="고급")[0] == ["C001", "C002", "C003", "C004", "C005"]
    found, content, _ = search(staff_min_grade="중급", region="강원")
    assert [row["name"] for row in content["clients"][0]["matched"]["staff"]] == ["강민재", "배준형"]
    # 입사일이 없는 인력은 재직 기간 조건에 맞지 않는다.
    assert search(staff_role="개발 리드", staff_min_tenure_months=1)[0] == []
    assert search(staff_role="개발리드")[0] == ["C001"]


def test_search_tells_what_to_do_when_nothing_matches(search):
    found, content, sources = search(project_tags=["그룹웨어"], project_min_amount_krw=1_000_000_000)

    assert (found, content["total"], sources) == ([], 0, [])
    assert "조건에 맞는 고객사가 없습니다" in content["note"]


def test_search_reports_how_many_were_left_out(search):
    found, content, _ = search(limit=2)

    assert found == ["C001", "C002"]
    assert content["total"] == 5
    assert content["note"] == "조건에 맞는 고객사 5곳 중 2곳만 보여 줍니다."


def test_search_rejects_values_outside_the_choices(call):
    from pydantic import ValidationError

    for args in ({"company_size": "medium"}, {"staff_min_grade": "senior"}, {"region": "서울특별시"}):
        with pytest.raises(ValidationError):
            call("select_clients_with_profile", **args)


@pytest.mark.parametrize(
    "args",
    [
        # 연도가 0 이하가 되는 재직 개월 수, DB의 BIGINT에 들어가지 않는 금액
        {"staff_min_tenure_months": 30_000},
        {"staff_min_tenure_months": 1201},
        {"project_min_amount_krw": 2**63},
    ],
)
def test_search_rejects_numbers_too_large_to_search_with(call, args):
    from pydantic import ValidationError

    # ValidationError여야 run_tools가 LLM에게 인자를 고치라고 알려 준다. 다른 오류는 답변 실패로 끝난다.
    with pytest.raises(ValidationError):
        call("select_clients_with_profile", **args)


def test_search_accepts_the_largest_numbers(search):
    assert search(staff_min_tenure_months=1200)[0] == []
    assert search(project_min_amount_krw=2**63 - 1)[0] == []


def test_search_by_tenure_on_a_date_too_early_to_count_back_finds_nobody(search):
    # 0001-03-01에서 6개월 전은 date로 적을 수 없다. 그만큼 재직한 사람은 없다.
    found, content, _ = search(staff_min_tenure_months=6, as_of_date="0001-03-01")

    assert (found, content["total"]) == ([], 0)
