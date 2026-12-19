"""모든 error를 docs/API.md의 공통 형식 {code, message}로 바꿔서 응답한다."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


INVALID_INPUT_MESSAGE = "요청 값이 올바르지 않습니다."
# API.md에서 endpoint마다 따로 정한 422 문구. 없으면 INVALID_INPUT_MESSAGE.
# key의 경로는 route에 등록된 경로이므로 앞의 /api가 없다.
INVALID_INPUT_MESSAGES = {
    ("POST", "/auth/login"): "이메일과 비밀번호를 입력해 주세요.",
    ("POST", "/conversations/{conversation_id}/messages"): "질문을 입력해 주세요.",
}


class AppError(Exception):
    """API.md에 정한 error. handler가 {code, message}로 응답한다."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status_code)


async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message)


async def handle_invalid_input(request: Request, exc: Exception) -> JSONResponse:
    route_path = getattr(request.scope.get("route"), "path", None)
    message = INVALID_INPUT_MESSAGES.get((request.method, route_path), INVALID_INPUT_MESSAGE)
    return error_response(422, "INVALID_INPUT", message)


async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
    """FastAPI가 직접 만드는 error. 405는 API.md에 없으므로 404로 응답한다."""
    if exc.status_code in (404, 405):
        return error_response(404, "NOT_FOUND", "요청한 대상을 찾을 수 없습니다.")
    if exc.status_code < 500:
        return await handle_invalid_input(request, exc)
    return await handle_unexpected_error(request, exc)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """원인은 서버 log에만 남기고 응답에는 넣지 않는다."""
    return error_response(
        500, "INTERNAL_ERROR", "서버에 문제가 생겼습니다. 잠시 뒤 다시 시도해 주세요."
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_invalid_input)
    app.add_exception_handler(HTTPException, handle_http_exception)
    app.add_exception_handler(Exception, handle_unexpected_error)
