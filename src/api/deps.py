"""endpoint가 함께 쓰는 login 확인, DB session, service 객체."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

from fastapi import Cookie, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.exceptions import AppError
from src.services.auth_service import AuthService, read_session
from src.services.chat_service import ChatService
from src.services.document_service import DocumentService

SESSION_COOKIE = "session"


def not_authenticated() -> AppError:
    return AppError(401, "NOT_AUTHENTICATED", "로그인이 필요합니다.")


def get_session_secret(request: Request) -> str:
    return request.app.state.settings.session_secret


async def current_consultant_id(
    request: Request, token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None
) -> int:
    """cookie의 서명과 발급 시각만 확인한다. DB는 조회하지 않는다."""
    if token is None:
        raise not_authenticated()
    consultant_id = read_session(token, get_session_secret(request))
    if consultant_id is None:
        raise not_authenticated()
    return consultant_id


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session


def get_auth_service(session: Annotated[AsyncSession, Depends(get_session)]) -> AuthService:
    return AuthService(session)


def get_document_service(session: Annotated[AsyncSession, Depends(get_session)]) -> DocumentService:
    return DocumentService(session)


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


def get_max_question_length(request: Request) -> int:
    return request.app.state.settings.max_question_length


def get_data_dir(request: Request) -> Path:
    return request.app.state.settings.data_dir


CurrentConsultantId = Annotated[int, Depends(current_consultant_id)]
SessionSecret = Annotated[str, Depends(get_session_secret)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
DataDir = Annotated[Path, Depends(get_data_dir)]
DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]
MaxQuestionLength = Annotated[int, Depends(get_max_question_length)]
