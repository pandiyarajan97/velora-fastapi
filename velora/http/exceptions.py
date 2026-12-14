"""HTTP Exceptions and FastAPI Exception Handler registration."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError


class HttpException(Exception):
    DEFAULT_MESSAGES = {
        400: "Bad Request",
        401: "Unauthenticated",
        403: "Forbidden",
        404: "Not Found",
        405: "Method Not Allowed",
        419: "Page Expired",
        422: "Unprocessable Content",
        429: "Too Many Requests",
        500: "Server Error",
        503: "Service Unavailable",
    }

    def __init__(self, status_code: int = 500, message: str = "", headers: dict[str, str] | None = None) -> None:
        super().__init__(message or self.DEFAULT_MESSAGES.get(status_code, "HTTP Error"))
        self.status_code = status_code
        self.headers = dict(headers or {})


class NotFoundHttpException(HttpException):
    def __init__(self, message: str = "Not Found", headers: dict[str, str] | None = None) -> None:
        super().__init__(404, message, headers)


class AuthenticationException(HttpException):
    def __init__(self, message: str = "Unauthenticated.") -> None:
        super().__init__(401, message)


class AuthorizationException(HttpException):
    def __init__(self, message: str = "This action is unauthorized.") -> None:
        super().__init__(403, message)


class ThrottleRequestsException(HttpException):
    def __init__(self, message: str = "Too Many Attempts.", headers: dict[str, str] | None = None) -> None:
        super().__init__(429, message, headers)


class MaintenanceModeException(HttpException):
    def __init__(self, message: str = "Service Unavailable", retry_after: int = 60) -> None:
        super().__init__(503, message, {"Retry-After": str(retry_after)} if retry_after else {})


class ValidationException(HttpException):
    def __init__(self, errors: dict[str, list[str]], message: str = "The given data was invalid.") -> None:
        super().__init__(422, message)
        self.errors = errors


class ModelNotFoundException(NotFoundHttpException):
    def __init__(self, model_name: str = "Model", ids: list[Any] | None = None) -> None:
        id_str = ", ".join(str(i) for i in (ids or []))
        super().__init__(f"No query results for model [{model_name}] {id_str}".strip())


def create_http_exception(status: int, message: str = "", headers: dict[str, str] | None = None) -> HttpException:
    if status == 401:
        return AuthenticationException(message or "Unauthenticated.")
    if status == 403:
        return AuthorizationException(message or "Forbidden")
    if status == 404:
        return NotFoundHttpException(message or "Not Found", headers)
    if status == 429:
        return ThrottleRequestsException(message or "Too Many Requests", headers)
    if status == 503:
        return MaintenanceModeException(message or "Service Unavailable")
    return HttpException(status, message, headers)


def format_pydantic_errors(err: ValidationError | RequestValidationError) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for item in err.errors():
        loc = [str(p) for p in item.get("loc", []) if p != "body"]
        field = ".".join(loc) if loc else "body"
        errors.setdefault(field, []).append(item.get("msg", "Invalid value"))
    return errors


def register_exception_handlers(fastapi_app: FastAPI, velora_app: Any) -> None:
    @fastapi_app.exception_handler(ValidationException)
    async def handle_validation_exc(request: Request, exc: ValidationException):
        return JSONResponse({"message": str(exc), "errors": exc.errors}, status_code=422)

    @fastapi_app.exception_handler(RequestValidationError)
    async def handle_fastapi_validation(request: Request, exc: RequestValidationError):
        return JSONResponse({"message": "The given data was invalid.", "errors": format_pydantic_errors(exc)}, status_code=422)

    @fastapi_app.exception_handler(ValidationError)
    async def handle_pydantic_validation(request: Request, exc: ValidationError):
        return JSONResponse({"message": "The given data was invalid.", "errors": format_pydantic_errors(exc)}, status_code=422)

    @fastapi_app.exception_handler(HttpException)
    async def handle_http_exc(request: Request, exc: HttpException):
        accept = request.headers.get("accept", "")
        if "text/html" in accept and not request.url.path.startswith("/api"):
            return HTMLResponse(
                f"<h1>{exc.status_code} -- {exc}</h1>",
                status_code=exc.status_code,
                headers=exc.headers,
            )
        return JSONResponse({"message": str(exc)}, status_code=exc.status_code, headers=exc.headers)

    @fastapi_app.exception_handler(Exception)
    async def handle_unhandled(request: Request, exc: Exception):
        if velora_app.bound("log"):
            velora_app.make("log").error(str(exc), {"exception": type(exc).__name__})
        debug = bool(velora_app.make("config").get("app.debug", False))
        payload: dict[str, Any] = {"message": str(exc) if debug else "Server Error"}
        if debug:
            payload["exception"] = type(exc).__name__
        return JSONResponse(payload, status_code=500)
