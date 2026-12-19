"""Security headers and content security policy for the web UI and API (AD-84)."""
from fastapi import FastAPI, Request

from app.config import served_over_https

CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",  # Tailwind/shadcn inject inline styles
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)

HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

# AD-66: on an https host, browsers keep to https for a year once they've seen this.
HSTS = "max-age=31536000; includeSubDomains"

# FastAPI's interactive API docs load their scripts from a CDN.
DOCS_PATHS = ("/docs", "/redoc")


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in HEADERS.items():
            if name == "Content-Security-Policy" and request.url.path.startswith(DOCS_PATHS):
                continue
            response.headers.setdefault(name, value)
        if served_over_https(request.app.state.settings, request.url.hostname):
            response.headers.setdefault("Strict-Transport-Security", HSTS)
        if request.url.path.startswith("/api/"):
            # AD-146: answers are private to whoever asked, so no browser or CDN (Vercel's included) keeps a copy.
            response.headers.setdefault("Cache-Control", "no-store")
        return response
