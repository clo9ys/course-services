import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.core.context import request_id_var
from src.domain.errors import (
    AccessDeniedError,
    ConflictError,
    DomainError,
    InvalidDataError,
    NotFoundError,
)
from src.infrastructure.integrations.signing import SignatureError
from src.infrastructure.rate_limit import RateLimitResult
from src.web.schemas.base import Error
from src.web.security import AuthenticationError

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"

STATUS_BY_ERROR: dict[type[DomainError], int] = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    AccessDeniedError: status.HTTP_403_FORBIDDEN,
    ConflictError: status.HTTP_409_CONFLICT,
    InvalidDataError: status.HTTP_422_UNPROCESSABLE_CONTENT,
}

DESCRIPTIONS = {
    400: "Некорректный запрос",
    401: "Ошибка аутентификации",
    403: "Недостаточно прав",
    404: "Ресурс не найден",
    409: "Операция противоречит текущему состоянию ресурса",
    422: "Некорректные данные запроса",
    429: "Превышен лимит запросов",
    503: "Сервис временно недоступен",
}


class RateLimitExceededError(Exception):
    def __init__(self, result: RateLimitResult) -> None:
        super().__init__("Rate limit exceeded")
        self.result = result


def error_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {
        code: {
            "model": Error,
            "description": DESCRIPTIONS[code],
            "content": {PROBLEM_JSON: {}},
        }
        for code in codes
    }


def problem(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or request_id_var.get()
    return JSONResponse(
        status_code=status_code,
        media_type=PROBLEM_JSON,
        headers=headers,
        content={
            "code": code,
            "message": message,
            "status": status_code,
            "path": request.url.path,
            "request_id": request_id,
        },
    )


def _validation_message(exc: RequestValidationError) -> str:
    parts = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ())[1:])
        parts.append(f"{location}: {error['msg']}" if location else error["msg"])
    return "; ".join(parts)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        status_code = next(
            (code for kind, code in STATUS_BY_ERROR.items() if isinstance(exc, kind)),
            status.HTTP_400_BAD_REQUEST,
        )
        return problem(request, status_code, exc.code, exc.message)

    @app.exception_handler(AuthenticationError)
    async def authentication_error(
        request: Request, exc: AuthenticationError
    ) -> JSONResponse:
        return problem(
            request,
            status.HTTP_401_UNAUTHORIZED,
            exc.code,
            exc.message,
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(RateLimitExceededError)
    async def rate_limit_error(
        request: Request, exc: RateLimitExceededError
    ) -> JSONResponse:
        return problem(
            request,
            status.HTTP_429_TOO_MANY_REQUESTS,
            "RATE_LIMIT_EXCEEDED",
            "Слишком много запросов, повторите позже",
            headers={
                "Retry-After": str(exc.result.retry_after),
                "X-RateLimit-Limit": str(exc.result.limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    @app.exception_handler(SignatureError)
    async def signature_error(request: Request, exc: SignatureError) -> JSONResponse:
        return problem(request, status.HTTP_401_UNAUTHORIZED, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return problem(
            request,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "VALIDATION_ERROR",
            _validation_message(exc),
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s", request.url.path, exc_info=exc)
        return problem(
            request,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "INTERNAL_ERROR",
            "Внутренняя ошибка сервиса",
        )
