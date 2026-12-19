"""AD-57: connect a Slack workspace with OAuth, and see the connection as active in settings."""
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from app.models import AuditLogEntry, SlackInstall
from app.slack import oauth
from tests.conftest import TEST_SESSION_SECRET
from tests.slack_helpers import BOT_TOKEN, CLIENT_ID, PUBLIC_URL, TEAM, FakeSlack, join, slack_settings


@pytest.fixture
def settings(settings):
    return slack_settings(settings)


@pytest.fixture
def slack(app):
    fake = FakeSlack()
    app.state.slack_transport = fake.transport
    return fake


@pytest.fixture
def member_client(app, owner_client):
    with join(app, owner_client, "max@example.com") as c:
        yield c


def start(client) -> str:
    """Press Connect: the state Slack will send back."""
    r = client.post("/api/slack/install")
    assert r.status_code == 200, r.text
    url = urlsplit(r.json()["url"])
    query = parse_qs(url.query)
    assert url.netloc == "slack.com" and url.path == "/oauth/v2/authorize"
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [f"{PUBLIC_URL}/api/slack/oauth/callback"]
    assert "app_mentions:read" in query["scope"][0] and "chat:write" in query["scope"][0]
    return query["state"][0]


def come_back(client, **params):
    """Slack sends the browser back. Its cookie is SameSite=Strict, so it doesn't come along."""
    saved = dict(client.cookies)
    client.cookies.clear()
    try:
        return client.get("/api/slack/oauth/callback", params=params, headers={"host": "desk.example.com"},
                          follow_redirects=False)
    finally:
        for k, v in saved.items():
            client.cookies.set(k, v)


def test_connect_and_see_it_active(owner_client, slack, app):
    before = owner_client.get("/api/slack").json()
    assert before == {"configured": True, "connected": False, "status": None, "team_name": "", "error": "",
                      "connected_at": None, "can_manage": True,
                      "notify_channel_id": None, "notify_channel_name": ""}

    r = come_back(owner_client, code="abc", state=start(owner_client))
    assert r.status_code == 303
    assert r.headers["location"] == f"{PUBLIC_URL}/settings/connections?slack=connected"
    exchanged = slack.called("oauth.v2.access")[0]
    assert exchanged["code"] == "abc" and exchanged["redirect_uri"] == f"{PUBLIC_URL}/api/slack/oauth/callback"

    after = owner_client.get("/api/slack").json()
    assert after["connected"] and after["status"] == "active" and after["team_name"] == TEAM["name"]
    with app.state.db.SessionLocal() as db:
        install = db.scalars(select(SlackInstall)).one()
        assert install.team_id == TEAM["id"] and BOT_TOKEN not in install.encrypted_token
        assert app.state.cipher.decrypt(install.encrypted_token) == BOT_TOKEN
        logged = db.scalars(select(AuditLogEntry).where(AuditLogEntry.entity == "slack_installs")).one()
        assert logged.user_id == install.installed_by_user_id and logged.action == "create"
    assert BOT_TOKEN not in owner_client.get("/api/slack").text


def test_cancel_or_tamper_connects_nothing(owner_client, slack):
    state = start(owner_client)
    assert come_back(owner_client, error="access_denied", state=state).headers["location"].endswith("slack=cancelled")
    assert come_back(owner_client, code="abc", state=state + "x").headers["location"].endswith("slack=expired")
    old = oauth.make_state(TEST_SESSION_SECRET, 1, 1, now=1)
    assert come_back(owner_client, code="abc", state=old).headers["location"].endswith("slack=expired")
    assert slack.called("oauth.v2.access") == []
    assert owner_client.get("/api/slack").json()["connected"] is False


def test_slack_refusing_the_code_connects_nothing(owner_client, slack):
    slack.replies["oauth.v2.access"] = {"ok": False, "error": "invalid_code"}
    assert come_back(owner_client, code="abc", state=start(owner_client)).headers["location"].endswith("slack=failed")
    assert owner_client.get("/api/slack").json()["connected"] is False


def test_disconnect_revokes_the_token(owner_client, slack):
    come_back(owner_client, code="abc", state=start(owner_client))
    assert owner_client.delete("/api/slack").status_code == 204
    assert [t for m, _, t in slack.calls if m == "auth.revoke"] == [BOT_TOKEN]
    assert owner_client.get("/api/slack").json()["connected"] is False


def test_a_server_without_slack_settings_says_so(owner_client, app):
    app.state.settings.slack_client_id = ""
    assert owner_client.get("/api/slack").json()["configured"] is False
    r = owner_client.post("/api/slack/install")
    assert r.status_code == 409 and r.json()["error"]["code"] == "slack_not_configured"


def test_members_see_the_connection_but_cannot_change_it(owner_client, slack, app, member_client):
    come_back(owner_client, code="abc", state=start(owner_client))
    seen = member_client.get("/api/slack").json()
    assert seen["connected"] and seen["can_manage"] is False
    assert member_client.post("/api/slack/install").status_code == 403
    assert member_client.delete("/api/slack").status_code == 403


def test_the_public_address_is_an_allowed_host(client):
    assert client.get("/api/health", headers={"host": "desk.example.com"}).status_code == 200
    assert client.get("/api/health", headers={"host": "evil.example.com"}).status_code == 400
