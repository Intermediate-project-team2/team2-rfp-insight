"""login, logout, 내 정보. 지금은 mock이라 계정과 cookie를 확인하지 않는다."""

from fastapi import APIRouter, Response

from src.api import mock_responses
from src.schemas.auth import Consultant, LoginRequest

SESSION_COOKIE = "session"
SESSION_MAX_AGE_SECONDS = 7 * 24 * 60 * 60

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(body: LoginRequest, response: Response) -> Consultant:
    response.set_cookie(
        SESSION_COOKIE, "mock", max_age=SESSION_MAX_AGE_SECONDS, httponly=True, samesite="lax"
    )
    return mock_responses.CONSULTANT


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="lax")


@router.get("/me")
async def get_me() -> Consultant:
    return mock_responses.CONSULTANT
