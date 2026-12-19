"""공고의 PDF, metadata, summary. 형식은 docs/API.md.

metadata만 DB에서 조회한다. PDF와 summary는 아직 mock이라 doc_id와 관계없이 R023을 반환한다.
"""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from src.api import mock_responses
from src.api.deps import DocumentServiceDep, current_consultant_id
from src.exceptions import AppError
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
async def get_metadata(doc_id: str, documents: DocumentServiceDep) -> DocumentMetadata:
    document = await documents.get_metadata(doc_id)
    if document is None:
        raise AppError(404, "NOT_FOUND", "공고를 찾을 수 없습니다.")
    return DocumentMetadata.model_validate(document)


@router.get("/summary")
async def get_summary(doc_id: str) -> DocumentSummary:
    return mock_responses.SUMMARY
