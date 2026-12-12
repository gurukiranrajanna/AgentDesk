"""Network lock-down for V1 (AD-20): localhost-only CORS and Host header check."""
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "[::1]", "::1"}


def is_local_origin(origin: str) -> bool:
    parts = urlsplit(origin)
    return parts.scheme in {"http", "https"} and (parts.hostname or "") in LOCAL_HOSTNAMES


def install(app: FastAPI, cors_origins: list[str]) -> None:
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
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])
