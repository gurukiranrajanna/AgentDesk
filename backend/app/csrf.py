"""CSRF protection for state-changing requests (AD-81).

On sign-in the server sets a readable `agentdesk_csrf` cookie holding the
token that is also sealed inside the signed session cookie. Every POST, PUT,
PATCH and DELETE under /api must send the same value in the X-CSRF-Token
header. A cross-site page can neither read the cookie nor set the header.
"""
import hmac

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app import sessions
from app.errors import error_body

CSRF_COOKIE = "agentdesk_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# No session exists yet for these, and they are rate limited instead.
EXEMPT = {"/api/auth/login", "/api/auth/setup", "/api/auth/signup"}


def _reject() -> JSONResponse:
    return JSONResponse(error_body("csrf_failed", "This request is missing a valid CSRF token."), status_code=403)


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        path = request.url.path
        if request.method in UNSAFE and path.startswith("/api/") and path not in EXEMPT:
            secret = request.app.state.settings.session_secret.get_secret_value()
            data = sessions.decode(secret, request.cookies.get(sessions.COOKIE_NAME))
            sent = request.headers.get(CSRF_HEADER, "")
            if data is not None and not (sent and hmac.compare_digest(sent, data.csrf)):
                return _reject()
            # With no session the route's own auth check answers 401.
        return await call_next(request)
