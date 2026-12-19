"""Shared setup for Discord tests: the bot's settings and a fake Discord REST API."""
import json
import re
import time

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr

PUBLIC_URL = "https://desk.example.com"
APP_ID = "1100000000000000001"
BOT_TOKEN = "discord-bot-token-for-tests"
GUILD = {"id": "2200000000000000001", "name": "Acme HQ"}
OTHER_GUILD = {"id": "2200000000000000002", "name": "Side project"}
GENERAL = {"id": "3300000000000000001", "name": "general", "type": 0, "position": 0, "guild_id": GUILD["id"]}
LAUNCH = {"id": "3300000000000000002", "name": "launch", "type": 0, "position": 1, "guild_id": GUILD["id"]}
VOICE = {"id": "3300000000000000003", "name": "Lounge", "type": 2, "position": 2, "guild_id": GUILD["id"]}

SIGNER = Ed25519PrivateKey.generate()
PUBLIC_KEY = SIGNER.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def discord_settings(settings):
    return settings.model_copy(update={
        "public_url": PUBLIC_URL, "discord_application_id": APP_ID, "discord_public_key": PUBLIC_KEY,
        "discord_bot_token": SecretStr(BOT_TOKEN),
    })


class FakeDiscord:
    """Answers the Discord REST calls AgentDesk makes, and records each one with its body."""

    def __init__(self):
        self.calls: list[tuple[str, str, object, str]] = []  # (method, path, body, auth header)
        self.guilds = [GUILD, OTHER_GUILD]
        self.channels = [GENERAL, LAUNCH, VOICE]
        self.replies: dict[tuple[str, str], tuple[int, object]] = {}
        self._id = 4400000000000000000

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v10")
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body, request.headers.get("authorization", "")))
        canned = self.replies.get((request.method, path))
        if canned is not None:
            status, data = canned
            return httpx.Response(status, json=data)
        status, data = self.default(request.method, path, body)
        return httpx.Response(status, json=data) if status != 204 else httpx.Response(204)

    def default(self, method: str, path: str, body) -> tuple[int, object]:
        if path == "/users/@me/guilds":
            return 200, self.guilds
        if m := re.fullmatch(r"/guilds/(\d+)", path):
            found = [g for g in self.guilds if g["id"] == m.group(1)]
            return (200, found[0]) if found else (404, {"code": 10004, "message": "Unknown Guild"})
        if re.fullmatch(r"/guilds/\d+/channels", path):
            return 200, self.channels
        if m := re.fullmatch(r"/channels/(\d+)", path):
            found = [c for c in self.channels if c["id"] == m.group(1)]
            return (200, found[0]) if found else (404, {"code": 10003, "message": "Unknown Channel"})
        if method in ("POST", "PATCH") and ("/messages" in path or "/webhooks/" in path):
            self._id += 1
            return 200, {"id": str(self._id), **(body or {})}
        if method == "PUT":
            return 200, []
        return 200, {"id": "5500000000000000001", **(body if isinstance(body, dict) else {})}

    def called(self, method: str, pattern: str) -> list:
        return [body for m, path, body, _ in self.calls if m == method and re.fullmatch(pattern, path)]

    @property
    def transport(self):
        return httpx.MockTransport(self)


def connect(owner_client, guild_id: str = GUILD["id"]):
    r = owner_client.put("/api/discord/server", json={"guild_id": guild_id})
    assert r.status_code == 200, r.text
    return r.json()


def send_interaction(client, payload: dict, *, signer: Ed25519PrivateKey = SIGNER, ts: str | None = None):
    """Discord calling the interactions endpoint, signed as Discord signs it."""
    from app.discord import verify

    body = json.dumps(payload).encode()
    ts = ts or str(int(time.time()))
    saved = dict(client.cookies)
    client.cookies.clear()  # Discord has no AgentDesk session
    try:
        return client.post("/api/discord/interactions", content=body, headers={
            "content-type": "application/json", "x-signature-timestamp": ts,
            "x-signature-ed25519": verify.sign(signer, ts, body), "host": "desk.example.com",
        })
    finally:
        for k, v in saved.items():
            client.cookies.set(k, v)


def command(sub: str, *, channel: str = GENERAL["id"], guild: str = GUILD["id"], user: str = "6600000000000000001",
            token: str = "interaction-token-1", **values) -> dict:
    """A use of /agentdesk <sub> as Discord sends it."""
    return {
        "id": "7700000000000000001", "application_id": APP_ID, "type": 2, "token": token, "guild_id": guild,
        "channel_id": channel, "member": {"user": {"id": user, "username": "pat"}},
        "data": {"name": "agentdesk", "type": 1, "options": [
            {"name": sub, "type": 1, "options": [{"name": k, "type": 3, "value": v} for k, v in values.items()]},
        ]},
    }
