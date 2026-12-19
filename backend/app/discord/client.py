"""A small Discord REST API client (AD-156).

Only the calls AgentDesk needs. Tests pass an httpx transport that fakes Discord, as they do for Slack.
Discord answers errors with an HTTP status and {"code": ..., "message": ...}; both become DiscordError.
"""
import httpx

API = "https://discord.com/api/v10"
TIMEOUT = 10.0


class DiscordError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code

    @property
    def token_dead(self) -> bool:
        """The bot token was reset or the application deleted."""
        return self.status == 401

    @property
    def gone(self) -> bool:
        """The server, channel or message isn't there, or the bot can no longer see it."""
        return self.status in (403, 404)


class DiscordClient:
    def __init__(self, token: str = "", transport: httpx.BaseTransport | None = None):
        self._token = token
        self._transport = transport

    def call(self, method: str, path: str, *, json: dict | list | None = None, bot: bool = True) -> dict | list:
        """A REST call. bot=False is for interaction webhooks, which the interaction's own token authorizes."""
        headers = {"User-Agent": "AgentDesk (https://github.com/gurukiranrajanna/AgentDesk, 2)"}
        if bot and self._token:
            headers["Authorization"] = f"Bot {self._token}"
        try:
            with httpx.Client(transport=self._transport, timeout=TIMEOUT) as http:
                r = http.request(method, API + path, json=json, headers=headers)
        except httpx.HTTPError as exc:
            raise DiscordError(0, "network_error") from exc
        if r.status_code == 204:
            return {}
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400:
            code = body.get("code") if isinstance(body, dict) else None
            raise DiscordError(r.status_code, str(code or ("rate_limited" if r.status_code == 429 else "error")))
        return body
