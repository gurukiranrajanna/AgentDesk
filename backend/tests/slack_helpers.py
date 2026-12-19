"""Shared setup for Slack tests: the Slack app's settings and a fake Slack Web API."""
import json
from urllib.parse import parse_qs

import httpx
from pydantic import SecretStr

PUBLIC_URL = "https://desk.example.com"
CLIENT_ID = "1234.5678"
SIGNING_SECRET = "slack-signing-secret-for-tests"
TEAM = {"id": "T0TEAM", "name": "Acme"}
BOT_TOKEN = "xoxb-test-bot-token-0001"
BOT_USER = "U0BOT"


def slack_settings(settings):
    return settings.model_copy(update={
        "public_url": PUBLIC_URL, "slack_client_id": CLIENT_ID,
        "slack_client_secret": SecretStr("slack-client-secret-for-tests"),
        "slack_signing_secret": SecretStr(SIGNING_SECRET),
        "slack_notify_seconds": 0,  # tests call notify.tick() themselves
    })


class FakeSlack:
    """Answers the Slack Web API methods AgentDesk calls, and records each call with its body."""

    def __init__(self):
        self.calls: list[tuple[str, dict, str]] = []  # (method, body, bearer token)
        self.replies: dict[str, dict | Exception] = {}
        self.users: dict[str, dict] = {}
        self.channels: list[dict] = []
        self._ts = 1700000000

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.removeprefix("/api/")
        if request.url.host != "slack.com":
            method = request.url.path  # a response_url on hooks.slack.com
        if request.headers.get("content-type", "").startswith("application/json"):
            body = json.loads(request.content or b"{}")
        elif request.content:
            body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        else:
            body = dict(request.url.params)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        self.calls.append((method, body, token))
        reply = self.replies.get(method)
        if isinstance(reply, Exception):
            raise reply
        if reply is not None:
            return httpx.Response(200, json=reply)
        return httpx.Response(200, json=self.default(method, body))

    def default(self, method: str, body: dict) -> dict:
        if method == "oauth.v2.access":
            return {"ok": True, "access_token": BOT_TOKEN, "bot_user_id": BOT_USER, "team": TEAM,
                    "scope": "chat:write,app_mentions:read"}
        if method == "users.info":
            user = self.users.get(body.get("user", ""))
            return {"ok": True, "user": user} if user else {"ok": False, "error": "user_not_found"}
        if method == "conversations.list":
            return {"ok": True, "channels": self.channels, "response_metadata": {"next_cursor": ""}}
        if method == "conversations.info":
            found = [c for c in self.channels if c["id"] == body.get("channel")]
            return {"ok": True, "channel": found[0]} if found else {"ok": False, "error": "channel_not_found"}
        if method in ("chat.postMessage", "chat.update"):
            self._ts += 1
            return {"ok": True, "channel": body.get("channel"), "ts": f"{self._ts}.000100"}
        return {"ok": True}

    def called(self, method: str) -> list[dict]:
        return [body for m, body, _ in self.calls if m == method]

    @property
    def transport(self):
        return httpx.MockTransport(self)


def join(app, owner_client, email: str, role: str = "member"):
    """A teammate invited by the owner, signed in on their own client."""
    from fastapi.testclient import TestClient

    token = owner_client.post("/api/workspace/invites", json={"email": email, "role": role}).json()["token"]
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    r = c.post("/api/auth/signup", json={"email": email, "password": "a long enough password", "invite_token": token})
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


def connect(app, owner_client, slack) -> None:
    """Owner connects the Slack workspace (AD-57), skipping the browser round trip."""
    from urllib.parse import parse_qs, urlsplit

    state = parse_qs(urlsplit(owner_client.post("/api/slack/install").json()["url"]).query)["state"][0]
    saved = dict(owner_client.cookies)
    owner_client.cookies.clear()
    try:
        r = owner_client.get("/api/slack/oauth/callback", params={"code": "abc", "state": state},
                             headers={"host": "desk.example.com"}, follow_redirects=False)
    finally:
        for k, v in saved.items():
            owner_client.cookies.set(k, v)
    assert r.headers["location"].endswith("slack=connected"), r.headers["location"]


def send_event(client, payload: dict, *, secret: str = SIGNING_SECRET, ts: str | None = None):
    """Slack calling the Events API, signed as Slack signs it."""
    import time

    from app.slack import verify

    body = json.dumps(payload).encode()
    ts = ts or str(int(time.time()))
    saved = dict(client.cookies)
    client.cookies.clear()  # Slack has no AgentDesk session
    try:
        return client.post("/api/slack/events", content=body, headers={
            "content-type": "application/json", "x-slack-request-timestamp": ts,
            "x-slack-signature": verify.sign(secret, ts, body), "host": "desk.example.com",
        })
    finally:
        for k, v in saved.items():
            client.cookies.set(k, v)
