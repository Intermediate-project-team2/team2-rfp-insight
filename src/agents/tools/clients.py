"""고객사 프로필(clients와 하위 테이블 3개)을 찾고 조회하는 도구(BACKLOG 14단계).

LLM에 주는 값과 출처의 quote는 src/db/models.py의 컬럼을 그대로 돌며 만든다. 컬럼을 추가해도 여기는 고치지 않는다.
검색 조건으로 쓰는 컬럼만 select_clients_with_profile의 인자와 src/db/crud.py의 search_clients를 함께 고친다.
"""

import hashlib
import json
from collections.abc import Callable
from datetime import date
from typing import Annotated

from langchain_core.tools import BaseTool, tool
from pydantic import Field
from sqlalchemy import Column
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agents.nodes import kst_today
from src.agents.state import Source
from src.db import crud
from src.db.models import Base, Client, CompanySize, Grade, QualificationType, Region

# 고객사 자신의 값(회사 기본값)을 가리키는 출처의 field. 하위 행의 field는 Client의 relationship 이름이다.
CLIENT_FIELD = Client.__tablename__
CHILDREN = tuple(Client.__mapper__.relationships.keys())


def _columns(row: Base) -> list[Column]:
    """LLM에 보여 줄 컬럼. DB가 매기는 순번(id)과 고객사를 가리키는 외래 키는 뺀다."""
    return [column for column in row.__table__.columns if column.identity is None and not column.foreign_keys]


def _describe(row: Base) -> dict:
    """한 행을 LLM에 줄 값으로 바꾼다. 날짜는 YYYY-MM-DD다."""
    values = {column.name: getattr(row, column.name) for column in _columns(row)}
    return {name: value.isoformat() if isinstance(value, date) else value for name, value in values.items()}


def _quote(row: Base) -> str:
    """한 행을 출처의 quote에 쓸 한 줄로 적는다. 비어 있는 값은 빼고, 컬럼의 label을 이름으로 쓴다."""
    parts: list[str] = []
    for column in _columns(row):
        value = getattr(row, column.name)
        if value is None:
            if "when_null" not in column.info:
                continue
            shown = column.info["when_null"]
        elif isinstance(value, bool):
            shown = "예" if value else "아니오"
        elif isinstance(value, int):
            shown = f"{value:,}"
        elif isinstance(value, date):
            shown = value.isoformat()
        elif isinstance(value, list):
            if value and all(isinstance(item, str) for item in value):
                shown = ", ".join(value)
            elif value:
                shown = json.dumps(value, ensure_ascii=False)
            elif column.info.get("schema") is not None:
                # JSON 목록은 비어 있는 것도 뜻이 있다(경력 없음).
                shown = "없음"
            else:
                continue
        else:
            shown = str(value)
        parts.append(f"{column.info.get('label', column.name)}: {shown}")
    return ", ".join(parts)


def row_source_id(client_id: str, field: str, quote: str) -> str:
    """하위 행(자격, 실적, 인력) 하나의 source_id. 예: "C001:projects:9f3a1c2e". 끝은 그 행의 글(quote)의 해시다.

    하위 행에는 CSV에 고유한 값이 없고, DB의 id와 순서는 다시 적재하면 바뀐다.
    대화에는 예전 도구 결과가 남으므로, 순서로 만들면 다시 적재한 뒤 같은 source_id가 다른 행을 가리킨다.
    글로 만들면 source_id가 같을 때 quote도 항상 같다. 글이 바뀐 행은 새 source_id를 받는다.
    """
    return f"{client_id}:{field}:{hashlib.sha256(quote.encode()).hexdigest()[:8]}"


def describe_client(client: Client, only: dict[str, set[int]] | None = None) -> tuple[dict, list[Source]]:
    """고객사 한 곳을 LLM에 줄 값과 출처 목록으로 바꾼다. 회사 기본값과 하위 행마다 출처가 하나씩 붙는다.

    only를 주면 그 안의 종류와 행만 "matched" 아래에 넣는다(검색 결과). 없으면 모든 하위 행을 넣는다(상세 조회).
    검색 결과와 상세 조회에서 같은 행은 source_id가 같다.
    """

    def source(source_id: str, field: str, quote: str) -> Source:
        return Source(
            source_id=source_id,
            doc_id=None,
            title=client.name,
            page=None,
            text=quote,
            quote_is_text=True,
            client_id=client.client_id,
            field=field,
        )

    described = {**_describe(client), "source_id": client.client_id}
    sources = [source(client.client_id, CLIENT_FIELD, _quote(client))]
    children: dict[str, list[dict]] = {}
    for field in CHILDREN if only is None else only:
        children[field] = []
        for row in getattr(client, field):
            if only is not None and row.id not in only[field]:
                continue
            quote = _quote(row)
            source_id = row_source_id(client.client_id, field, quote)
            children[field].append({**_describe(row), "source_id": source_id})
            sources.append(source(source_id, field, quote))
    if only is None:
        described.update(children)
    else:
        described["matched"] = children
    return described, sources


def _dump(content: dict) -> str:
    return json.dumps(content, ensure_ascii=False)


def build_client_tools(
    session_factory: async_sessionmaker[AsyncSession],
    min_name_similarity: float,
    today: Callable[[], date] = kst_today,
) -> list[BaseTool]:
    """min_name_similarity는 설정값(configs/)이고 LLM이 고르는 인자가 아니다. today는 기준일을 비웠을 때 쓰는 오늘 날짜다."""

    @tool(response_format="content_and_artifact", parse_docstring=True)
    async def select_clients_with_profile(
        name: str | None = None,
        company_size: CompanySize | None = None,
        region: Region | None = None,
        is_large_group: bool | None = None,
        not_sanctioned: bool = False,
        qualification_type: QualificationType | None = None,
        qualification_codes: list[str] | None = None,
        project_tags: list[str] | None = None,
        project_min_amount_krw: Annotated[int | None, Field(ge=0, le=crud.MAX_BIGINT)] = None,
        project_completed_from: date | None = None,
        project_completed_to: date | None = None,
        exclude_subcontract: bool = False,
        staff_role: str | None = None,
        staff_min_grade: Grade | None = None,
        staff_min_tenure_months: Annotated[int | None, Field(ge=0, le=crud.MAX_MONTHS)] = None,
        staff_available_by: date | None = None,
        as_of_date: date | None = None,
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> tuple[str, list[Source]]:
        """조건에 맞는 고객사를 찾아 client_id와 회사 기본값, 조건에 맞은 자격·실적·인력을 돌려준다.

        공고의 참가 자격을 충족하는 고객사를 찾거나, 이름으로 고객사의 client_id를 알아낼 때 쓴다.
        필요한 조건만 넣는다. 넣은 조건은 모두 만족해야 한다. 조건을 하나도 넣지 않으면 모든 고객사를 돌려준다.
        결과의 matched에는 조건에 맞은 행만 있다. 고객사의 전체 프로필은 select_profile_with_client_ids로 조회한다.

        Args:
            name: 고객사 이름. 사용자가 말한 그대로 넣는다. 예: "가람웨어". 비슷한 이름도 찾고,
                결과의 name_similarity(0~1)와 실제 이름을 보고 같은 고객사인지 판단한다.
            company_size: 기업 규모. 중소기업은 소기업과 중기업을 합친 말이므로 이 조건으로는 찾지 않고 결과의 값을 본다.
            region: 본점 소재지. 시·도의 짧은 이름으로 넣는다. 예: "부산광역시"는 "부산", "강원특별자치도"는 "강원"
            is_large_group: 상호출자제한기업집단 소속 여부
            not_sanctioned: true면 기준일에 부정당업자 제재 중이 아닌 고객사만 찾는다.
            qualification_type: 기준일에 유효한 이 자격을 가진 고객사. 소프트웨어사업자(업종코드 1468),
                정보통신공사업(업종코드 0036), 직접생산확인(세부품명번호별 직접생산확인증명서)
            qualification_codes: 기준일에 유효한 이 코드의 자격을 모두 가진 고객사. 업종코드 또는 세부품명번호.
                예: 정보시스템개발서비스 ["8111159901"], 정보시스템유지관리서비스 ["8111189901"],
                소프트웨어유지및지원서비스 ["8111229901"]
            project_tags: 실적의 주제어 목록. 공고에 쓰인 낱말 그대로 넣는다. 예: ["그룹웨어"], ["디지털트윈", "BIM"]
                실적의 이름이나 분류에 하나라도 들어 있는 실적을 찾는다. 모두 필요한지는 결과를 보고 판단한다.
            project_min_amount_krw: 실적 한 건의 계약 금액이 이 값 이상. 원 단위 정수. 예: 5억 원은 500000000
            project_completed_from: 실적의 완료일이 이 날짜 이후. YYYY-MM-DD
            project_completed_to: 실적의 완료일이 이 날짜 이전. YYYY-MM-DD
            exclude_subcontract: true면 하도급으로 수행한 실적을 뺀다.
                실적 조건(project_*, exclude_subcontract)은 한 실적이 모두 만족해야 한다.
            staff_role: 인력의 역할. 공고의 사업관리자, 사업책임자, 총괄책임자는 "PM"으로 넣는다.
            staff_min_grade: 인력의 기술등급이 이 등급 이상. 초급 < 중급 < 고급 < 특급
            staff_min_tenure_months: 인력이 기준일까지 이 개월 수 이상 재직. 예: 재직 6개월 이상은 6
            staff_available_by: 인력을 이 날짜까지 투입할 수 있음. YYYY-MM-DD
                인력 조건(staff_*)은 한 사람이 모두 만족해야 한다.
            as_of_date: 제재, 자격의 유효기간, 재직 기간을 따지는 기준일. YYYY-MM-DD. 비우면 오늘이다.
                공고의 입찰 마감일이나 사용자가 말한 날짜를 기준으로 판단할 때 넣는다.
            limit: 돌려줄 고객사 수. 1~20
        """
        as_of = as_of_date or today()
        async with session_factory() as session:
            result = await crud.search_clients(
                session,
                min_name_similarity=min_name_similarity,
                as_of=as_of,
                name=name,
                company_size=company_size,
                region=region,
                is_large_group=is_large_group,
                not_sanctioned=not_sanctioned,
                qualification_type=qualification_type,
                qualification_codes=qualification_codes or (),
                project_tags=project_tags or (),
                project_min_amount_krw=project_min_amount_krw,
                project_completed_from=project_completed_from,
                project_completed_to=project_completed_to,
                exclude_subcontract=exclude_subcontract,
                staff_role=staff_role,
                staff_min_grade=staff_min_grade,
                staff_min_tenure_months=staff_min_tenure_months,
                staff_available_by=staff_available_by,
                limit=limit,
            )
        clients: list[dict] = []
        sources: list[Source] = []
        for match in result.matches:
            described, client_sources = describe_client(match.client, only=match.matched)
            if match.name_similarity is not None:
                described["name_similarity"] = round(match.name_similarity, 2)
            clients.append(described)
            sources.extend(client_sources)

        notes = []
        if result.total == 0:
            notes.append(
                "조건에 맞는 고객사가 없습니다. 지어내지 말고, 조건을 줄여 다시 찾거나(예: project_tags를 빼고 금액만) 없다고 답하세요."
            )
        elif result.total > len(clients):
            notes.append(f"조건에 맞는 고객사 {result.total}곳 중 {len(clients)}곳만 보여 줍니다.")
        content = {"as_of_date": as_of.isoformat(), "total": result.total, "clients": clients, "note": " ".join(notes)}
        return _dump(content), sources

    @tool(response_format="content_and_artifact", parse_docstring=True)
    async def select_profile_with_client_ids(client_ids: list[str]) -> tuple[str, list[Source]]:
        """client_id로 고객사의 전체 프로필(회사 기본값, 자격, 실적, 인력)을 조회한다.

        고객사가 공고의 참가 자격을 충족하는지 판단할 때는 이 도구로 프로필을 먼저 확인한다.
        회사 기본값과 자격·실적·인력의 행마다 source_id가 붙는다.
        자격의 valid_from, valid_to가 null이면 유효기간의 제한이 없다는 뜻이다.
        인력의 experience가 빈 목록이면 경력이 없다는 뜻이고, null이면 프로필에 적혀 있지 않다는 뜻이다.
        인력의 available_from이 null이면 다른 사업에 묶여 있지 않다는 뜻이다.
        그 밖의 값이 null이면 프로필에 적혀 있지 않은 값이다. 추측하지 않는다.

        Args:
            client_ids: 고객사 식별자 목록. 예: ["C001", "C005"]
        """
        async with session_factory() as session:
            found = await crud.get_clients(session, client_ids)
        clients: list[dict] = []
        sources: list[Source] = []
        for client in found:
            described, client_sources = describe_client(client)
            clients.append(described)
            sources.extend(client_sources)
        found_ids = {client.client_id for client in found}
        content = {"clients": clients, "not_found": [client_id for client_id in client_ids if client_id not in found_ids]}
        return _dump(content), sources

    return [select_clients_with_profile, select_profile_with_client_ids]
