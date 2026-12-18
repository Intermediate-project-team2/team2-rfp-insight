"""endpoint가 함께 쓰는 login 확인, DB session, service 객체."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Cookie, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.exceptions import AppError
from src.services.auth_service import AuthService, read_session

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


CurrentConsultantId = Annotated[int, Depends(current_consultant_id)]
SessionSecret = Annotated[str, Depends(get_session_secret)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
