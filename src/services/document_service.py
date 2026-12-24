"""공고 metadata의 조회와 적재, 공고 PDF 찾기. CSV는 데이터 파트가 만든 파일이며 열 이름을 그대로 컬럼 이름으로 쓴다."""

import csv
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from src.db import crud
from src.db.models import Document

# CSV에서 읽는 열. 이 밖의 열(verified, budget_check, g2b_budget_krw, other_notices 등)은 저장하지 않는다.
REQUIRED_TEXT_COLUMNS = ("file_name", "agency", "project_name", "category")
TEXT_COLUMNS = (
    "budget_type",
    "budget_quote",
    "duration_basis",
    "duration_text",
    "deadline_quote",
    "deadline_source",
    "notice_no",
)
LIST_COLUMNS = ("domain", "tech_tags", "keywords")
POSITIVE_INTEGER_COLUMNS = ("budget_krw", "budget_page", "duration_days", "duration_page", "deadline_page")
CSV_COLUMNS = (
    "doc_id",
    "duplicate_of",
    *REQUIRED_TEXT_COLUMNS,
    *TEXT_COLUMNS,
    *LIST_COLUMNS,
    *POSITIVE_INTEGER_COLUMNS,
    "vat_included",
    "bid_deadline",
    "notice_date",
)

_DOC_ID = re.compile(r"R\d{3}")
_DEADLINE_FORMATS = ("%Y-%m-%d", "%Y-%m-%dT%H:%M")


class DocumentCsvError(ValueError):
    """적재할 수 없는 CSV. errors는 화면에 한 줄씩 그대로 표시할 수 있다."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def _positive_integer(value: str) -> int:
    if not value.isascii() or not value.isdigit() or int(value) == 0:
        raise ValueError("1 이상의 정수가 아닙니다")
    return int(value)


def _boolean(value: str) -> bool:
    if value not in ("true", "false"):
        raise ValueError("true 또는 false가 아닙니다")
    return value == "true"


def _date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("YYYY-MM-DD 형식의 날짜가 아닙니다") from None


def _deadline(value: str) -> dict:
    """bid_deadline을 날짜, 시각, 원래 값으로 나눈다. 날짜만 있으면 시각은 None."""
    for date_format in _DEADLINE_FORMATS:
        try:
            parsed = datetime.strptime(value, date_format)
        except ValueError:
            continue
        has_time = date_format != _DEADLINE_FORMATS[0]
        return {
            "bid_deadline_date": parsed.date(),
            "bid_deadline_time": parsed.time() if has_time else None,
            "bid_deadline_raw": value,
        }
    raise ValueError("YYYY-MM-DD 또는 YYYY-MM-DDTHH:MM 형식이 아닙니다")


def _convert(raw: dict[str, str]) -> tuple[dict, list[tuple[str, str]]]:
    """CSV 한 행을 documents의 한 행으로 바꾼다. 틀린 값은 (열 이름, 이유)로 모은다."""
    value = {name: (raw[name] or "").strip() for name in CSV_COLUMNS}
    row: dict = {"doc_id": value["doc_id"], "duplicate_of": value["duplicate_of"] or None}
    errors: list[tuple[str, str]] = []

    def convert(column: str, converter) -> None:
        if not value[column]:
            row[column] = None
            return
        try:
            row[column] = converter(value[column])
        except ValueError as error:
            errors.append((column, f"{error} ({value[column]})"))

    if not _DOC_ID.fullmatch(value["doc_id"]):
        errors.append(("doc_id", f"R023처럼 R과 숫자 3자리가 아닙니다 ({value['doc_id']})"))
    for column in REQUIRED_TEXT_COLUMNS:
        row[column] = value[column]
        if not value[column]:
            errors.append((column, "값이 없습니다"))
    # 파일 시스템마다 한글 자모를 다르게 저장하므로 한 가지로 맞춘다.
    row["file_name"] = unicodedata.normalize("NFC", row["file_name"])
    for column in TEXT_COLUMNS:
        row[column] = value[column] or None
    for column in LIST_COLUMNS:
        row[column] = [item.strip() for item in value[column].split(";") if item.strip()]
    for column in POSITIVE_INTEGER_COLUMNS:
        convert(column, _positive_integer)
    convert("vat_included", _boolean)
    convert("notice_date", _date)

    row.update(bid_deadline_date=None, bid_deadline_time=None, bid_deadline_raw=None)
    if value["bid_deadline"]:
        try:
            row.update(_deadline(value["bid_deadline"]))
        except ValueError as error:
            errors.append(("bid_deadline", f"{error} ({value['bid_deadline']})"))
    return row, errors


def read_documents_csv(path: Path) -> list[dict]:
    """CSV를 documents에 넣을 행 목록으로 바꾼다. 틀린 곳이 하나라도 있으면 모두 모아 DocumentCsvError."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = [name for name in CSV_COLUMNS if name not in (reader.fieldnames or [])]
        if missing:
            raise DocumentCsvError([f"필요한 열이 없습니다: {', '.join(missing)}"])
        raw_rows = list(reader)
    if not raw_rows:
        raise DocumentCsvError(["공고가 한 건도 없습니다."])

    rows: list[dict] = []
    errors: list[str] = []
    for line, raw in enumerate(raw_rows, start=2):
        row, row_errors = _convert(raw)
        rows.append(row)
        label = row["doc_id"] or f"{line}번째 줄"
        errors += [f"{label}: {column}, {reason}" for column, reason in row_errors]

    doc_ids = [row["doc_id"] for row in rows]
    for column in ("doc_id", "file_name"):
        values = [row[column] for row in rows if row[column]]
        for repeated in sorted({value for value in values if values.count(value) > 1}):
            errors.append(f"{repeated}: {column}, 파일에 두 번 이상 있습니다")
    for row in rows:
        original = row["duplicate_of"]
        if original is not None and (original == row["doc_id"] or original not in doc_ids):
            errors.append(f"{row['doc_id']}: duplicate_of, 이 파일에 있는 다른 공고가 아닙니다 ({original})")
    if errors:
        raise DocumentCsvError(errors)
    return rows


def pdf_name(file_name: str) -> str:
    """원본이 hwp여도 화면에는 변환한 PDF를 표시한다. 이름은 같고 확장자만 다르다."""
    return f"{Path(file_name).stem}.pdf"


def find_pdf(data_dir: Path, file_name: str) -> Path | None:
    """공고의 PDF 경로. 없으면 None.

    DB의 file_name은 NFC지만 macOS에서 복사한 파일은 이름이 NFD일 수 있고, Linux는 둘을 다른 이름으로 본다.
    """
    for form in ("NFC", "NFD"):
        path = data_dir / "raw" / "PDF" / unicodedata.normalize(form, pdf_name(file_name))
        if path.is_file():
            return path
    return None


class DocumentService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_metadata(self, doc_id: str) -> Document | None:
        return await crud.get_document(self._session, doc_id)

    async def get_original(self, document: Document) -> Document:
        """중복 공고면 대표 공고, 아니면 그 공고 자신. 중복 공고의 PDF는 따로 두지 않으므로 대표 공고의 것을 쓴다."""
        if document.duplicate_of is None:
            return document
        original = await crud.get_document(self._session, document.duplicate_of)
        # duplicate_of는 외래 키라 대표 공고가 반드시 있다.
        assert original is not None
        return original

    async def load(self, rows: list[dict]) -> tuple[int, int]:
        """read_documents_csv의 결과를 저장한다. (새로 넣은 건수, 값을 바꾼 건수)를 돌려준다."""
        existing = await crud.get_documents(self._session, [row["doc_id"] for row in rows])
        await crud.upsert_documents(self._session, rows)
        await self._session.commit()
        return len(rows) - len(existing), len(existing)
