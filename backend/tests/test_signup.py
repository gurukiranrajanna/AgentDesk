"""AD-37: more than one person can have an account. Two people signed in at once never see each other's data."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.models import AuditLogEntry, User, WorkspaceInvite, utcnow
from tests.conftest import OWNER

ALICE = {"email": "alice@example.com", "password": "alice has a long password"}
BOB = {"email": "bob@example.com", "password": "bob has a long password"}


def _client(app) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def _signed_in(c: TestClient) -> TestClient:
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


def _sign_up(app, creds: dict, **extra):
    c = _client(app)
    r = c.post("/api/auth/signup", json={**creds, **extra})
    return c, r


@pytest.fixture
def open_signup(app):
    app.state.settings.signup = "open"
    return app


def _names(c):
    return sorted(p["name"] for p in c.get("/api/projects").json())


def test_two_people_signed_in_at_once_see_only_their_own_data(open_signup, owner_client):
    a, ra = _sign_up(open_signup, ALICE)
    b, rb = _sign_up(open_signup, BOB)
    assert ra.status_code == rb.status_code == 201
    with a, b:
        _signed_in(a), _signed_in(b)
        a_pid = a.post("/api/projects", json={"name": "Alice's shop"}).json()["id"]
        b_pid = b.post("/api/projects", json={"name": "Bob's blog"}).json()["id"]
        owner_client.post("/api/projects", json={"name": "Owner's plan"})

        assert _names(a) == ["Alice's shop"]
        assert _names(b) == ["Bob's blog"]
        assert _names(owner_client) == ["Owner's plan"]
        assert a.get(f"/api/projects/{b_pid}").status_code == 404
        assert b.get(f"/api/projects/{a_pid}").status_code == 404
        assert a.get("/api/auth/me").json()["email"] == "alice@example.com"
        assert b.get("/api/auth/me").json()["email"] == "bob@example.com"

        # Signing one out leaves the other signed in.
        assert a.post("/api/auth/logout").status_code == 204
        assert a.get("/api/projects").status_code == 401
        assert _names(b) == ["Bob's blog"]


def test_a_new_account_gets_its_own_workspace_when_signup_is_open(open_signup, owner_client):
    c, _ = _sign_up(open_signup, ALICE)
    with c:
        _signed_in(c)
        (ws,) = c.get("/api/workspaces").json()
        assert ws["role"] == "owner" and ws["current"] is True
        assert [m["email"] for m in c.get("/api/workspace").json()["members"]] == ["alice@example.com"]


def test_signup_needs_an_invite_by_default(app, owner_client):
    assert owner_client.get("/api/auth/status").json()["signup"] == "invite"
    _, r = _sign_up(app, ALICE)
    assert r.status_code == 403 and r.json()["error"]["code"] == "invite_required"
    with app.state.db.SessionLocal() as s:
        assert s.query(User).count() == 1


def test_signing_up_with_an_invite_joins_that_workspace_only(app, owner_client):
    owner_client.post("/api/projects", json={"name": "Team project"})
    token = owner_client.post("/api/workspace/invites", json={"email": "alice@example.com"}).json()["token"]
    c, r = _sign_up(app, {**ALICE, "email": "Alice@Example.com"}, invite_token=token)
    assert r.status_code == 201, r.text
    assert r.json()["email"] == "alice@example.com"
    with c:
        _signed_in(c)
        (ws,) = c.get("/api/workspaces").json()  # no extra workspace of her own
        assert ws["role"] == "member" and ws["name"] == "My workspace"
        assert _names(c) == ["Team project"]
    assert owner_client.get(f"/api/invites/{token}").json()["status"] == "accepted"


def test_an_invite_for_someone_else_cannot_make_an_account(app, owner_client):
    token = owner_client.post("/api/workspace/invites", json={"email": "carol@example.com"}).json()["token"]
    _, r = _sign_up(app, ALICE, invite_token=token)
    assert r.status_code == 409 and r.json()["error"]["code"] == "invite_invalid"
    assert _sign_up(app, ALICE, invite_token="made-up")[1].status_code == 409


def test_an_expired_invite_cannot_make_an_account(app, owner_client):
    made = owner_client.post("/api/workspace/invites", json={"email": "alice@example.com"}).json()
    with app.state.db.SessionLocal() as s:
        s.get(WorkspaceInvite, made["id"]).expires_at = utcnow() - timedelta(seconds=1)
        s.commit()
    assert _sign_up(app, ALICE, invite_token=made["token"])[1].json()["error"]["code"] == "invite_invalid"


def test_one_account_per_email(open_signup, owner_client):
    assert _sign_up(open_signup, ALICE)[1].status_code == 201
    r = _sign_up(open_signup, {**ALICE, "email": "ALICE@example.com"})[1]
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    assert _sign_up(open_signup, {**OWNER, "password": "another long password"})[1].status_code == 409


def test_the_new_user_can_sign_in_again(open_signup, owner_client):
    _sign_up(open_signup, ALICE)
    with _client(open_signup) as c:
        assert c.post("/api/auth/login", json=ALICE).status_code == 200
        _signed_in(c)
        assert c.get("/api/projects").status_code == 200


def test_signup_before_setup_is_refused(open_signup, client):
    r = client.post("/api/auth/signup", json=ALICE)
    assert r.status_code == 409 and r.json()["error"]["code"] == "setup_needed"
    assert client.get("/api/auth/status").json()["setup_needed"] is True


def test_short_passwords_are_refused(open_signup, owner_client):
    assert _sign_up(open_signup, {**ALICE, "password": "short"})[1].status_code == 422


def test_failed_signups_are_rate_limited(app, owner_client):
    for _ in range(5):
        assert _sign_up(app, ALICE)[1].status_code == 403
    r = _sign_up(app, ALICE)[1]
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_the_new_account_is_in_the_audit_log(open_signup, owner_client):
    _sign_up(open_signup, ALICE)
    with open_signup.state.db.SessionLocal() as s:
        alice = s.query(User).filter_by(email="alice@example.com").one()
        account = s.query(AuditLogEntry).filter_by(entity="users", entity_id=str(alice.id)).one()
        assert account.action == "create" and account.user_id is None  # nobody was signed in yet
        assert "password_hash" in account.fields and "alice" not in account.fields
        member = s.query(AuditLogEntry).filter_by(entity="workspace_members").order_by(AuditLogEntry.id.desc()).first()
        assert member.user_id == alice.id
