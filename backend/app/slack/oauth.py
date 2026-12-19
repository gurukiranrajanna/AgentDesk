"""Slack's OAuth install flow (AD-57).

The session cookie is SameSite=Strict, so the browser doesn't send it when Slack redirects back. The
`state` parameter carries who started the install instead: the workspace, the user and an expiry, signed
with the session secret. Nobody can forge one, and an old one stops working after STATE_SECONDS.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
STATE_SECONDS = 600

# What the bot may do. Each later ticket's needs are here, so a workspace installs once.
BOT_SCOPES = (
    "app_mentions:read",  # AD-58: an @AgentDesk mention in a channel
    "channels:history",  # AD-60: replies in a thread the bot is part of (events message.channels, message.groups)
    "groups:history",
    "channels:read",  # AD-58, AD-61: the channel pickers
    "channels:join",  # AD-58: join a public channel when it's linked to a project
    "groups:read",
    "chat:write",  # replies, approvals and notifications
    "chat:write.customize",  # an agent's reply shows under the agent's name
    "users:read",  # AD-58: who wrote a message, matched to a member by email
    "users:read.email",
)


@dataclass(frozen=True)
class InstallState:
    workspace_id: int
    user_id: int


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret: str, payload: str) -> str:
    return _b64(hmac.new(secret.encode(), b"slack-install:" + payload.encode(), hashlib.sha256).digest())


def make_state(secret: str, workspace_id: int, user_id: int, now: float | None = None) -> str:
    payload = _b64(json.dumps({"w": workspace_id, "u": user_id, "t": int(now or time.time()),
                               "n": secrets.token_urlsafe(8)}).encode())
    return f"{payload}.{_sign(secret, payload)}"


def read_state(secret: str, state: str, now: float | None = None) -> InstallState | None:
    if not state or "." not in state:
        return None
    payload, sig = state.rsplit(".", 1)
    if not hmac.compare_digest(sig, _sign(secret, payload)):
        return None
    try:
        raw = json.loads(_unb64(payload))
        issued, ws, user = int(raw["t"]), int(raw["w"]), int(raw["u"])
    except (ValueError, KeyError, TypeError):
        return None
    if (now or time.time()) - issued > STATE_SECONDS:
        return None
    return InstallState(workspace_id=ws, user_id=user)


def redirect_uri(public_url: str) -> str:
    return public_url.rstrip("/") + "/api/slack/oauth/callback"


def authorize_url(client_id: str, public_url: str, state: str) -> str:
    query = {"client_id": client_id, "scope": ",".join(BOT_SCOPES), "redirect_uri": redirect_uri(public_url), "state": state}
    return f"{AUTHORIZE_URL}?{urlencode(query)}"
