"""모든 error를 docs/API.md의 공통 형식 {code, message}로 바꿔서 응답한다."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status_code)


async def handle_invalid_input(request: Request, exc: Exception) -> JSONResponse:
    return error_response(422, "INVALID_INPUT", "요청 값이 올바르지 않습니다.")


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
    app.add_exception_handler(RequestValidationError, handle_invalid_input)
    app.add_exception_handler(HTTPException, handle_http_exception)
    app.add_exception_handler(Exception, handle_unexpected_error)
