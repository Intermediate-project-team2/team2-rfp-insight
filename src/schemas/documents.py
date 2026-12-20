"""공고 metadata와 summary 응답. 형식은 docs/API.md 10, 11번."""

from datetime import date, time

from pydantic import BaseModel, ConfigDict


class DocumentMetadata(BaseModel):
    """documents 테이블의 한 행 그대로. key 이름은 데이터 파트의 CSV 열 이름과 같다."""

    model_config = ConfigDict(from_attributes=True)

    doc_id: str
    duplicate_of: str | None
    file_name: str
    agency: str
    project_name: str
    category: str
    domain: list[str]
    tech_tags: list[str]
    keywords: list[str]
    budget_krw: int | None
    budget_type: str | None
    vat_included: bool | None
    budget_page: int | None
    budget_quote: str | None
    duration_days: int | None
    duration_basis: str | None
    duration_text: str | None
    duration_page: int | None
    # 마감은 KST다. 날짜만 아는 마감은 time이 null이다.
    bid_deadline_date: date | None
    bid_deadline_time: time | None
    bid_deadline_raw: str | None
    deadline_page: int | None
    deadline_quote: str | None
    deadline_source: str | None
    notice_no: str | None
    notice_date: date | None


class SummaryItem(BaseModel):
    label: str
    values: list[str]
    page: int | None


class DocumentSummary(BaseModel):
    items: list[SummaryItem]
