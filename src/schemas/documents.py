"""공고 metadata와 summary 응답. 형식은 docs/API.md 10, 11번."""

from datetime import date, datetime

from pydantic import BaseModel


class DocumentMetadata(BaseModel):
    doc_id: str
    notice_number: str | None
    title: str
    organization: str
    budget: int | None
    published_at: date | None
    deadline_at: datetime | None


class SummaryItem(BaseModel):
    label: str
    values: list[str]
    page: int | None


class DocumentSummary(BaseModel):
    items: list[SummaryItem]
