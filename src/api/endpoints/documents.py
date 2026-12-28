"""공고의 PDF, metadata, summary. 형식은 docs/API.md.

metadata는 DB에서, PDF는 데이터 폴더에서 찾는다. summary는 아직 mock이라 doc_id와 관계없이 같은 값을 반환한다.
"""

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from src.api import mock_responses
from src.api.deps import DataDir, DocumentServiceDep, current_consultant_id
from src.exceptions import AppError
from src.schemas.documents import DocumentMetadata, DocumentSummary
from src.services.document_service import find_pdf

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/documents/{doc_id}", tags=["documents"], dependencies=[Depends(current_consultant_id)]
)


@router.get("/raw", response_class=FileResponse)
async def get_raw(doc_id: str, documents: DocumentServiceDep, data_dir: DataDir) -> FileResponse:
    document = await documents.get_metadata(doc_id)
    if document is None:
        raise AppError(404, "NOT_FOUND", "문서를 찾을 수 없습니다.")
    original = await documents.get_original(document)
    path = find_pdf(data_dir, original.file_name)
    if path is None:
        logger.warning("PDF 파일 없음: doc_id=%s", document.doc_id)
        raise AppError(404, "NOT_FOUND", "PDF 파일을 찾을 수 없습니다.")
    return FileResponse(
        path,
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
