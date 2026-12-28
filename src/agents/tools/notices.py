"""documents 테이블에서 공고를 찾고 metadata를 조회하는 도구."""

import json
from datetime import date
from typing import Annotated, Literal

from langchain_core.tools import BaseTool, tool
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agents.state import Source
from src.db import crud
from src.db.models import Document

# 데이터 파트가 정한 값(metadata_100.csv). 값이 바뀌면 여기도 고친다.
Category = Literal["신규구축", "고도화", "차세대·재구축", "운영", "유지보수", "컨설팅·PMC", "ISP·ISMP", "타당성조사"]
Domain = Literal[
    "교육",
    "행정·업무지원",
    "산업·기업지원",
    "연구·과학",
    "환경·에너지·수자원",
    "재난·안전",
    "문화·관광",
    "교통",
    "의료·보건",
    "국제협력(ODA)",
    "복지·고용",
    "재정·조달·금융",
    "체육",
    "농림·축산·수산",
]

# 데이터는 사업기간의 1개월을 30일로 저장한다(계약일로부터 8개월 = 240일).
DAYS_PER_MONTH = 30
NO_LOCATION = "공고 문서 안의 위치를 모릅니다. 답에 쓰려면 retrieve_with_query_and_doc_ids로 이 공고의 본문에서 근거를 찾으세요."
NOT_FOUND_IN_DOCUMENT = "공고 문서에서는 위치를 찾지 못했습니다."


def _without_location(origin: str | None) -> dict:
    """위치를 모르는 값에 붙인다. 본문을 검색해도 근거가 없을 때 답변에 적을 문구를 함께 준다."""
    if origin is None:
        return {"source_id": None, "location": NO_LOCATION, "if_not_found_say": NOT_FOUND_IN_DOCUMENT}
    return {
        "source_id": None,
        "location": NO_LOCATION,
        "origin": origin,
        "if_not_found_say": f"{origin} 기준이며 {NOT_FOUND_IN_DOCUMENT}",
    }


def describe_document(document: Document) -> tuple[dict, list[Source]]:
    """공고 한 건을 LLM에 줄 값과 출처 목록으로 바꾼다. 문서 위치(page, 원문)를 아는 값에만 출처가 붙는다."""
    doc_id = document.doc_id
    title = document.project_name
    # 공고 자체를 가리키는 출처. 목록에서 공고를 소개할 때 쓴다.
    sources = [Source(source_id=doc_id, doc_id=doc_id, title=title, page=None, text=None, quote_is_text=False)]

    def location(name: str, page: int | None, text: str | None, origin: str | None) -> dict:
        if page is None or not text:
            return _without_location(origin)
        source_id = f"{doc_id}:{name}"
        sources.append(
            Source(source_id=source_id, doc_id=doc_id, title=title, page=page, text=text, quote_is_text=True)
        )
        return {"source_id": source_id}

    budget = duration = deadline = notice = None
    if document.budget_krw is not None:
        origin = "나라장터" if "나라장터" in (document.budget_type or "") else None
        budget = {
            "value_krw": document.budget_krw,
            "type": document.budget_type,
            "vat_included": document.vat_included,
            **location("budget", document.budget_page, document.budget_quote, origin),
        }
    if document.duration_days is not None or document.duration_text is not None:
        duration = {
            "days": document.duration_days,
            "text": document.duration_text,
            "basis": document.duration_basis,
            **location("duration", document.duration_page, document.duration_text, None),
        }
    if document.bid_deadline_date is not None:
        origin = document.deadline_source if document.deadline_source not in (None, "문서") else None
        deadline = {
            "date": document.bid_deadline_date.isoformat(),
            "time": None if document.bid_deadline_time is None else document.bid_deadline_time.strftime("%H:%M"),
            **location("deadline", document.deadline_page, document.deadline_quote, origin),
        }
    if document.notice_no is not None or document.notice_date is not None:
        notice = {
            "no": document.notice_no,
            "date": None if document.notice_date is None else document.notice_date.isoformat(),
            **_without_location(None),
        }
    described = {
        "doc_id": doc_id,
        "project_name": title,
        "agency": document.agency,
        "category": document.category,
        "domain": document.domain,
        "tech_tags": document.tech_tags,
        "budget": budget,
        "duration": duration,
        "deadline": deadline,
        "notice": notice,
    }
    return described, sources


def _dump(content: dict) -> str:
    return json.dumps(content, ensure_ascii=False)


def build_notice_tools(
    session_factory: async_sessionmaker[AsyncSession], min_name_similarity: float
) -> list[BaseTool]:
    """min_name_similarity는 설정값(configs/)이고 LLM이 고르는 인자가 아니다."""

    @tool(response_format="content_and_artifact", parse_docstring=True)
    async def select_rfp_with_metadata(
        agency: str | None = None,
        project_name: str | None = None,
        keywords: list[str] | None = None,
        category: Category | None = None,
        domain: Domain | None = None,
        budget_min: Annotated[int | None, Field(ge=0, le=crud.MAX_BIGINT)] = None,
        budget_max: Annotated[int | None, Field(ge=0, le=crud.MAX_BIGINT)] = None,
        duration_months_min: Annotated[float | None, Field(ge=0, le=crud.MAX_MONTHS)] = None,
        duration_months_max: Annotated[float | None, Field(ge=0, le=crud.MAX_MONTHS)] = None,
        deadline_from: date | None = None,
        deadline_to: date | None = None,
        sort: crud.DocumentSort = "relevance",
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> tuple[str, list[Source]]:
        """조건에 맞는 입찰 공고를 찾아 doc_id와 주요 값을 돌려준다. 어느 공고인지 정하거나 공고 목록을 만들 때 쓴다.

        필요한 조건만 넣는다. 넣은 조건은 모두 만족해야 한다(agency와 project_name만 예외).

        Args:
            agency: 발주기관 이름. 사용자가 말한 그대로 넣는다. 예: "한국수자원공사"
            project_name: 사업명. 사용자가 말한 그대로 넣는다. 예: "스마트 가로등 통합관제"
                agency와 project_name은 비슷한 이름도 찾고, 둘 중 하나만 비슷해도 결과에 넣는다.
                결과의 agency_similarity, project_name_similarity(0~1)와 실제 이름을 보고 같은 공고인지 판단한다.
            keywords: 주제어 목록. 특정 공고가 아니라 주제로 여러 공고를 찾을 때 쓴다. 예: ["가로등"], ["챗봇"]
                하나라도 들어 있는 공고를 찾고, 많이 들어 있는 공고를 앞에 둔다.
            category: 사업 유형
            domain: 사업 분야
            budget_min: 예산이 이 값 이상. 원 단위 정수. 예: 100억 원은 10000000000
            budget_max: 예산이 이 값 이하. 원 단위 정수
            duration_months_min: 사업기간이 이 값 이상. 개월 단위. 1년은 12
            duration_months_max: 사업기간이 이 값 이하. 개월 단위
            deadline_from: 제출 마감이 이 날짜 이후. YYYY-MM-DD
            deadline_to: 제출 마감이 이 날짜 이전. YYYY-MM-DD
            sort: relevance(조건과 비슷한 순), budget_desc(예산 큰 순), budget_asc(예산 작은 순),
                deadline_asc(마감 빠른 순), deadline_desc(마감 늦은 순)
            limit: 돌려줄 공고 수. 1~20
        """
        def days(months: float | None) -> int | None:
            return None if months is None else round(months * DAYS_PER_MONTH)

        async with session_factory() as session:
            result = await crud.search_documents(
                session,
                min_name_similarity=min_name_similarity,
                agency=agency,
                project_name=project_name,
                keywords=keywords or (),
                category=category,
                domain=domain,
                budget_min=budget_min,
                budget_max=budget_max,
                duration_days_min=days(duration_months_min),
                duration_days_max=days(duration_months_max),
                deadline_from=deadline_from,
                deadline_to=deadline_to,
                sort=sort,
                limit=limit,
            )
        documents: list[dict] = []
        sources: list[Source] = []
        for match in result.matches:
            described, document_sources = describe_document(match.document)
            scores = {
                "agency_similarity": match.agency_similarity,
                "project_name_similarity": match.project_name_similarity,
                "keyword_matches": match.keyword_matches,
            }
            for name, value in scores.items():
                if value is not None:
                    described[name] = round(value, 2)
            documents.append(described)
            sources.extend(document_sources)

        notes = []
        if result.total == 0:
            notes.append("조건에 맞는 공고가 없습니다. 지어내지 말고, 조건을 넓혀 다시 찾거나 없다고 답하세요.")
        elif result.total > len(documents):
            notes.append(f"조건에 맞는 공고 {result.total}건 중 {len(documents)}건만 보여 줍니다.")
        if result.missing:
            notes.append(
                f"다른 조건에는 맞지만 범위 조건이나 정렬에 쓴 값(예산, 사업기간, 마감)이 비어 있어 뺀 공고가 "
                f"{result.missing}건 있습니다. 순위, 합계, 건수를 답할 때 '값 미기재 {result.missing}건 제외'라고 함께 적으세요."
            )
        content = {
            "total": result.total,
            "missing_value_count": result.missing,
            "documents": documents,
            "note": " ".join(notes),
        }
        return _dump(content), sources

    @tool(response_format="content_and_artifact", parse_docstring=True)
    async def select_metadata_with_doc_ids(doc_ids: list[str]) -> tuple[str, list[Source]]:
        """doc_id로 공고의 metadata(발주기관, 예산, 사업기간, 제출 마감, 공고번호, 공고일, 분류)를 조회한다.

        예산, 사업기간, 마감, 공고번호처럼 metadata에 있는 값은 본문 검색보다 이 도구로 먼저 확인한다.
        값마다 source_id가 붙는다. source_id가 null인 값은 공고 문서 안의 위치를 모르는 값이다.

        Args:
            doc_ids: 공고 식별자 목록. 예: ["R023", "R031"]
        """
        async with session_factory() as session:
            found = await crud.get_documents(session, doc_ids)
        documents: list[dict] = []
        sources: list[Source] = []
        for document in found:
            described, document_sources = describe_document(document)
            documents.append(described)
            sources.extend(document_sources)
        found_ids = {document.doc_id for document in found}
        content = {"documents": documents, "not_found": [doc_id for doc_id in doc_ids if doc_id not in found_ids]}
        return _dump(content), sources

    return [select_rfp_with_metadata, select_metadata_with_doc_ids]
