"""공고의 PDF, metadata, summary. 지금은 mock이라 login만 확인하고 doc_id와 관계없이 R023을 반환한다."""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from src.api import mock_responses
from src.api.deps import current_consultant_id
from src.schemas.documents import DocumentMetadata, DocumentSummary

router = APIRouter(
    prefix="/documents/{doc_id}", tags=["documents"], dependencies=[Depends(current_consultant_id)]
)


@router.get("/raw", response_class=FileResponse)
async def get_raw(doc_id: str) -> FileResponse:
    return FileResponse(
        mock_responses.PDF_PATH,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline"},
    )


@router.get("/metadata")
async def get_metadata(doc_id: str) -> DocumentMetadata:
    return mock_responses.METADATA


@router.get("/summary")
async def get_summary(doc_id: str) -> DocumentSummary:
    return mock_responses.SUMMARY
