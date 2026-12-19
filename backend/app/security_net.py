"""Network lock-down (AD-20): localhost-only CORS and a Host header check.

A hosted server (AD-147) also allows its own address, and with a proxy secret it answers only requests that
came through the Vercel frontend, which sets the secret header on each one.
"""
import hmac
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "[::1]", "::1"}


def is_local_origin(origin: str) -> bool:
    parts = urlsplit(origin)
    return parts.scheme in {"http", "https"} and (parts.hostname or "") in LOCAL_HOSTNAMES


def install(app: FastAPI, cors_origins: list[str], public_url: str = "", extra_hosts: list[str] | None = None) -> None:
    bad = [o for o in cors_origins if not is_local_origin(o)]
    if bad:
        raise ValueError(f"CORS origins must be localhost addresses in V1, got: {', '.join(bad)}")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )
    # Rejects requests whose Host header is not local, which blocks DNS-rebinding attacks.
    hosts = ["localhost", "127.0.0.1", "[::1]"]
    # AD-57: the public address set by the admin (for Slack's callbacks) is the one other host allowed.
    public_host = urlsplit(public_url).hostname if public_url else None
    if public_host:
        hosts.append(public_host)
    hosts.extend(extra_hosts or [])  # AD-147: the hosted backend's own address, for the proxy and health checks
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)


PROXY_HEADER = "x-agentdesk-proxy"
# The host's own health checks don't come through the proxy. The health route says only whether the app is up.
UNPROXIED_PATHS = {"/api/health"}


def install_proxy_guard(app: FastAPI, secret: str) -> None:
    """AD-147: refuse requests that didn't come through the Vercel proxy, and use its visitor IP for rate limits."""
    from app.errors import error_body

    @app.middleware("http")
    async def proxy_guard(request: Request, call_next):
        if request.url.path not in UNPROXIED_PATHS:
            sent = request.headers.get(PROXY_HEADER, "")
            if not (sent and hmac.compare_digest(sent.encode(), secret.encode())):
                return JSONResponse(error_body("not_via_proxy", "Open AgentDesk at its usual address."), status_code=403)
            # Vercel sets x-real-ip itself, and only Vercel knows the secret, so a visitor can't choose this value.
            request.state.client_ip = request.headers.get("x-real-ip", "")
        return await call_next(request)
