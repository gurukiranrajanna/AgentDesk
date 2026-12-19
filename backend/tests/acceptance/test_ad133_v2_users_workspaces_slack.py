"""AD-133 acceptance: V2 users, workspaces and Slack, end to end through the API.

The ticket's acceptance: two users never see each other's data, and a Slack @ message gets the same reply as
the web. Each V2 ticket it covers also has its own detailed tests; the map below keeps that true as code moves.
WhatsApp (AD-62, AD-63) waits on the choice of provider, so its tests come with that code.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.models import User
from app.passwords import hash_password
from tests.chat_helpers import messages, post, setup_team
from tests.slack_helpers import BOT_USER, FakeSlack, connect, send_event, slack_settings

TESTS = Path(__file__).resolve().parents[1]
BOB = {"email": "bob@example.com", "password": "bob has a long password"}
CAROL = {"email": "carol@example.com", "password": "carol has a long password"}

# Each covered ticket, and the test files that check it in detail.
COVERED = {
    "AD-36": ["test_workspace_invites.py"],
    "AD-37": ["test_signup.py"],
    "AD-38": ["test_isolation.py"],
    "AD-39": ["test_roles.py"],
    "AD-40": ["test_postgres.py"],
    "AD-41": ["test_cross_project_resolver.py"],
    "AD-42": ["test_summon_permissions.py"],
    "AD-43": ["test_summon_context.py"],
    "AD-44": ["test_summon_log.py"],
    "AD-57": ["test_slack_install.py"],
    "AD-58": ["test_slack_routing.py"],
    "AD-59": ["test_slack_approvals.py"],
    "AD-60": ["test_slack_threads.py"],
    "AD-61": ["test_slack_notify.py"],
    "AD-116": ["test_invite_api.py"],
    "AD-118": ["test_summon_log_query.py"],
    "AD-156": ["test_discord_connection.py"],  # Discord, chosen in place of WhatsApp
    "AD-157": ["test_discord_routing.py"],
}
# WhatsApp was set aside for Discord (AD-156, AD-157). These still require tests if WhatsApp code ever appears.
WAITING = {"AD-62": "WhatsApp set aside for Discord", "AD-63": "WhatsApp set aside for Discord"}


def _client(app) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def _sign_in(c: TestClient, creds: dict) -> TestClient:
    r = c.post("/api/auth/login", json=creds)
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


@pytest.fixture
def bob(app, owner_client):
    """A stranger who signed up on their own, so they own a separate workspace."""
    app.state.settings.signup = "open"
    with _client(app) as c:
        assert c.post("/api/auth/signup", json=BOB).status_code == 201
        c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
        yield c


@pytest.fixture
def carol(app, owner_client):
    """Someone with an account and no workspace yet, ready to accept an invite."""
    with app.state.db.SessionLocal() as s:
        s.add(User(email=CAROL["email"], password_hash=hash_password(CAROL["password"])))
        s.commit()
    with _client(app) as c:
        yield _sign_in(c, CAROL)


@pytest.mark.parametrize("ticket", sorted(COVERED))
def test_each_covered_ticket_has_its_own_tests(ticket):
    for name in COVERED[ticket]:
        path = TESTS / name
        assert path.exists(), f"{ticket}: {name} is missing"
        assert ticket in path.read_text(), f"{ticket}: {name} doesn't say it checks {ticket}"


@pytest.mark.parametrize("ticket", sorted(WAITING))
def test_whatsapp_tests_come_with_the_whatsapp_code(ticket):
    built = (TESTS.parent / "app" / "whatsapp.py").exists() or (TESTS.parent / "app" / "routes" / "whatsapp.py").exists()
    if not built:
        pytest.skip(f"{ticket}: {WAITING[ticket]}")
    assert any(ticket in p.read_text() for p in TESTS.glob("test_whatsapp*.py")), f"{ticket} has code but no tests"


def test_two_people_never_see_each_others_data(owner_client, bob, stub):
    alice_project = setup_team(owner_client)
    stub.script("Alice's plan.")
    post(owner_client, alice_project, "@ceo our private plan")
    bob_project = bob.post("/api/projects", json={"name": "Bob shop"}).json()["id"]

    assert [p["id"] for p in bob.get("/api/projects").json()] == [bob_project]
    assert alice_project not in [p["id"] for p in bob.get("/api/projects").json()]
    for path in (f"/api/projects/{alice_project}", f"/api/projects/{alice_project}/messages",
                 f"/api/projects/{alice_project}/agents", f"/api/projects/{alice_project}/runs"):
        assert bob.get(path).status_code == 404, path
    assert bob.post(f"/api/projects/{alice_project}/messages", json={"content": "@ceo hi"}).status_code == 404
    assert "Alice's plan." not in bob.get("/api/audit/summons").text

    assert bob_project not in [p["id"] for p in owner_client.get("/api/projects").json()]
    assert owner_client.get(f"/api/projects/{bob_project}").status_code == 404
    assert [m["content"] for m in messages(owner_client, alice_project)] == ["@ceo our private plan", "Alice's plan."]


def test_an_invited_member_shares_the_workspace_but_not_its_controls(owner_client, carol):
    project = owner_client.post("/api/projects", json={"name": "Launch"}).json()["id"]
    assert carol.get(f"/api/projects/{project}").status_code == 403  # no workspace yet, so nothing to see

    made = owner_client.post("/api/workspace/invites", json={"email": CAROL["email"], "role": "member"}).json()
    assert carol.post("/api/invites/accept", json={"token": made["token"]}).status_code == 200
    assert carol.get(f"/api/projects/{project}").status_code == 200

    owner_id = next(m["user_id"] for m in owner_client.get("/api/workspace").json()["members"]
                    if m["email"] == "owner@example.com")
    assert carol.patch(f"/api/workspace/members/{owner_id}", json={"role": "member"}).status_code == 403
    assert carol.post("/api/workspace/invites", json={"email": "dan@example.com"}).status_code == 403

    carol_id = next(m["user_id"] for m in owner_client.get("/api/workspace").json()["members"]
                    if m["email"] == CAROL["email"])
    assert owner_client.delete(f"/api/workspace/members/{carol_id}").status_code == 204
    assert carol.get(f"/api/projects/{project}").status_code in (403, 404)


def test_an_invite_only_works_once_and_only_for_its_address(owner_client, carol, bob):
    made = owner_client.post("/api/workspace/invites", json={"email": CAROL["email"], "role": "member"}).json()
    assert bob.post("/api/invites/accept", json={"token": made["token"]}).status_code == 409
    assert carol.post("/api/invites/accept", json={"token": made["token"]}).status_code == 200
    assert owner_client.delete(f"/api/workspace/invites/{made['id']}").status_code == 409  # already used


SLACK_CHANNEL = {"id": "C0WEB", "name": "website", "is_private": False, "is_member": False}
OWNER_SLACK = {"id": "U0OWNER", "profile": {"email": "Owner@Example.com"}}


class TestSlack:

    @pytest.fixture
    def settings(self, settings):
        return slack_settings(settings)

    @pytest.fixture
    def slack(self, app):
        fake = FakeSlack()
        fake.channels = [SLACK_CHANNEL]
        fake.users = {OWNER_SLACK["id"]: OWNER_SLACK}
        app.state.slack_transport = fake.transport
        return fake

    def _mention(self, text, ts):
        event = {"type": "app_mention", "user": "U0OWNER", "text": text, "ts": ts, "channel": SLACK_CHANNEL["id"]}
        return {"type": "event_callback", "team_id": "T0TEAM", "event_id": f"Ev{ts}", "event": event}

    def test_a_slack_at_message_gets_the_same_reply_as_the_web(self, app, owner_client, slack, stub):
        connect(app, owner_client, slack)
        project = setup_team(owner_client)
        assert owner_client.put(f"/api/projects/{project}/slack-channel",
                                json={"channel_id": SLACK_CHANNEL["id"]}).status_code == 200

        stub.script("Ship on Friday.")
        post(owner_client, project, "@ceo when do we ship?")
        web = messages(owner_client, project)[-1]

        stub.script("Ship on Friday.")
        assert send_event(owner_client, self._mention(f"<@{BOT_USER}> @ceo when do we ship?",
                                                      "1700000300.000100")).status_code == 200
        from_slack = messages(owner_client, project)[-1]
        assert (from_slack["content"], from_slack["agent_id"]) == (web["content"], web["agent_id"])
        [reply] = slack.called("chat.postMessage")
        assert reply["text"] == "Ship on Friday." and reply["thread_ts"] == "1700000300.000100"
