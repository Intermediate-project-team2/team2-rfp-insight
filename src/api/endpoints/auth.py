"""login, logout, 내 정보. 형식은 docs/API.md 2~4번."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from src.api.deps import (
    SESSION_COOKIE,
    AuthServiceDep,
    CurrentConsultantId,
    SessionSecret,
    current_consultant_id,
    not_authenticated,
)
from src.exceptions import AppError
from src.schemas.auth import Consultant, LoginRequest
from src.services.auth_service import SESSION_MAX_AGE_SECONDS, sign_session

router = APIRouter(prefix="/auth", tags=["auth"])


def to_schema(consultant) -> Consultant:
    return Consultant(consultant_id=consultant.id, name=consultant.name, email=consultant.email)


@router.post("/login")
async def login(
    body: LoginRequest, response: Response, auth: AuthServiceDep, secret: SessionSecret
) -> Consultant:
    consultant = await auth.login(body.email, body.password)
    if consultant is None:
        raise AppError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다.")
    response.set_cookie(
        SESSION_COOKIE,
        sign_session(consultant.id, secret),
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return to_schema(consultant)


@router.post("/logout", status_code=204, dependencies=[Depends(current_consultant_id)])
async def logout(response: Response) -> None:
    # 서버에 session을 저장하지 않으므로 cookie만 지운다.
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="lax")


@router.get("/me")
async def get_me(consultant_id: CurrentConsultantId, auth: AuthServiceDep) -> Consultant:
    consultant = await auth.get_consultant(consultant_id)
    if consultant is None:
        raise not_authenticated()
    return to_schema(consultant)
