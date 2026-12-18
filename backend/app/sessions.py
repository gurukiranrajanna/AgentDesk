"""Signed session cookie for the single owner (AD-19).

The cookie holds the user id, the issue time and a CSRF token, signed with
HMAC-SHA256 using AGENTDESK_SESSION_SECRET. It is httpOnly and SameSite=Strict.
No server-side table is needed, which keeps the AD-75 schema unchanged.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

COOKIE_NAME = "agentdesk_session"
MAX_AGE_SECONDS = 7 * 24 * 3600


@dataclass(frozen=True)
class SessionData:
    user_id: int
    issued_at: int
    csrf: str
    # The workspace the user is working in (AD-36). Empty means their first one.
    workspace_id: int | None = None


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret: str, payload: str) -> str:
    return _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())


def new_session(user_id: int, workspace_id: int | None = None) -> SessionData:
    return SessionData(user_id=user_id, issued_at=int(time.time()), csrf=secrets.token_urlsafe(32), workspace_id=workspace_id)


def encode(secret: str, data: SessionData) -> str:
    raw = {"u": data.user_id, "t": data.issued_at, "c": data.csrf}
    if data.workspace_id is not None:
        raw["w"] = data.workspace_id
    payload = _b64(json.dumps(raw).encode())
    return f"{payload}.{_sign(secret, payload)}"


def decode(secret: str, token: str | None, now: float | None = None) -> SessionData | None:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(sig, _sign(secret, payload)):
        return None
    try:
        raw = json.loads(_unb64(payload))
        ws = raw.get("w")
        data = SessionData(
            user_id=int(raw["u"]), issued_at=int(raw["t"]), csrf=str(raw["c"]), workspace_id=int(ws) if ws is not None else None
        )
    except (ValueError, KeyError, TypeError):
        return None
    if (now or time.time()) - data.issued_at > MAX_AGE_SECONDS:
        return None
    return data
