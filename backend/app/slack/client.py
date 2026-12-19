"""A small Slack Web API client (AD-57).

Only the calls AgentDesk needs. Tests pass an httpx transport that fakes Slack, the same way flows fake
n8n (AD-30). Slack answers 200 with {"ok": false, "error": ...} for most failures, so both are SlackError.
"""
import httpx

API = "https://slack.com/api/"
TIMEOUT = 10.0

# Errors that mean the token is no longer any good: the app was removed or the token revoked.
DEAD_TOKEN = frozenset({"invalid_auth", "account_inactive", "token_revoked", "token_expired", "not_authed"})


class SlackError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code

    @property
    def token_dead(self) -> bool:
        return self.code in DEAD_TOKEN


class SlackClient:
    def __init__(self, token: str = "", transport: httpx.BaseTransport | None = None):
        self._token = token
        self._transport = transport

    def call(self, method: str, *, json: dict | None = None, data: dict | None = None, params: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        try:
            with httpx.Client(transport=self._transport, timeout=TIMEOUT) as http:
                if json is not None:
                    r = http.post(API + method, json=json, headers=headers)
                elif data is not None:
                    r = http.post(API + method, data=data, headers=headers)
                else:
                    r = http.get(API + method, params=params or {}, headers=headers)
        except httpx.HTTPError as exc:
            raise SlackError("network_error") from exc
        if r.status_code == 429:
            raise SlackError("ratelimited")
        try:
            body = r.json()
        except ValueError:
            raise SlackError(f"http_{r.status_code}") from None
        if not body.get("ok"):
            raise SlackError(str(body.get("error") or f"http_{r.status_code}"))
        return body

    def oauth_access(self, client_id: str, client_secret: str, code: str, redirect_uri: str) -> dict:
        return self.call("oauth.v2.access", data={
            "client_id": client_id, "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri,
        })

    def revoke(self) -> None:
        self.call("auth.revoke", data={})
