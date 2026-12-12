"""One error shape for every API error (AD-89).

    {"error": {"code": "not_found", "message": "Project 7 was not found.", "details": []}}

A server error never returns a stack trace.
"""
import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("agentdesk")


class ApiError(Exception):
    """Raise from any route to return a standard error."""

    def __init__(self, status: int, code: str, message: str, details: list[Any] | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or []
        self.headers: dict[str, str] = {}

    def with_headers(self, headers: dict[str, str]) -> "ApiError":
        self.headers = headers
        return self


def not_found(what: str, ident: object) -> ApiError:
    return ApiError(404, "not_found", f"{what} {ident} was not found.")


def conflict(message: str, details: list[Any] | None = None) -> ApiError:
    return ApiError(409, "conflict", message, details)


def error_body(code: str, message: str, details: list[Any] | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or []}}


def _code_for(status: int) -> str:
    try:
        return HTTPStatus(status).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "error"


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(
            error_body(exc.code, exc.message, exc.details), status_code=exc.status, headers=exc.headers
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return JSONResponse(
            error_body(_code_for(exc.status_code), message), status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            error_body("validation_error", "Some fields are missing or have the wrong type.", details),
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def _server_error(_: Request, exc: Exception):
        log.error("Unhandled error: %s", type(exc).__name__)  # no message: it may hold secrets
        return JSONResponse(error_body("internal_error", "Something went wrong on the server."), status_code=500)
