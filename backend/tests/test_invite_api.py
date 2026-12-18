"""AD-116: owners and admins list the workspace's invites and revoke open ones; a revoked invite can't be accepted."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.models import User, WorkspaceInvite, utcnow
from app.passwords import hash_password

BOB = {"email": "bob@example.com", "password": "bob has a long password"}
CAROL = {"email": "carol@example.com", "password": "carol has a long password"}


def _client(app) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def _sign_in(c: TestClient, creds: dict) -> TestClient:
    r = c.post("/api/auth/login", json=creds)
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


def _add_user(app, creds: dict) -> None:
    with app.state.db.SessionLocal() as s:
        s.add(User(email=creds["email"], password_hash=hash_password(creds["password"])))
        s.commit()


def _invite(c, email="bob@example.com", role="member"):
    r = c.post("/api/workspace/invites", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def bob(app, owner_client):
    _add_user(app, BOB)
    with _client(app) as c:
        yield _sign_in(c, BOB)


def test_list_shows_invites_newest_first_without_tokens(owner_client):
    first = _invite(owner_client, "a@example.com")
    second = _invite(owner_client, "b@example.com", role="admin")
    rows = owner_client.get("/api/workspace/invites").json()
    assert [r["id"] for r in rows] == [second["id"], first["id"]]
    assert rows[0]["role"] == "admin" and rows[0]["status"] == "valid"
    assert rows[0]["invited_by"] == "owner@example.com"
    assert all("token" not in r for r in rows)


def test_list_can_filter_by_status(owner_client):
    keep = _invite(owner_client, "a@example.com")
    gone = _invite(owner_client, "b@example.com")
    owner_client.delete(f"/api/workspace/invites/{gone['id']}")
    assert [r["id"] for r in owner_client.get("/api/workspace/invites?status=valid").json()] == [keep["id"]]
    assert [r["id"] for r in owner_client.get("/api/workspace/invites?status=revoked").json()] == [gone["id"]]
    assert owner_client.get("/api/workspace/invites?status=nonsense").status_code == 422


def test_reinviting_shows_the_old_invite_as_revoked(owner_client):
    old = _invite(owner_client)
    new = _invite(owner_client)
    by_id = {r["id"]: r["status"] for r in owner_client.get("/api/workspace/invites").json()}
    assert by_id == {old["id"]: "revoked", new["id"]: "valid"}


def test_an_expired_invite_lists_as_expired(app, owner_client):
    made = _invite(owner_client)
    with app.state.db.SessionLocal() as s:
        s.get(WorkspaceInvite, made["id"]).expires_at = utcnow() - timedelta(minutes=1)
        s.commit()
    assert owner_client.get("/api/workspace/invites").json()[0]["status"] == "expired"


def test_a_revoked_invite_cannot_be_accepted(owner_client, bob):
    made = _invite(owner_client)
    r = owner_client.delete(f"/api/workspace/invites/{made['id']}")
    assert r.status_code == 200 and r.json()["status"] == "revoked" and r.json()["revoked_at"]
    assert bob.get(f"/api/invites/{made['token']}").json()["status"] == "revoked"
    r = bob.post("/api/invites/accept", json={"token": made["token"]})
    assert r.status_code == 409 and "revoked" in r.json()["error"]["message"]
    assert [m["email"] for m in owner_client.get("/api/workspace").json()["members"]] == ["owner@example.com"]


def test_an_accepted_invite_adds_the_member_and_cannot_be_revoked(owner_client, bob):
    made = _invite(owner_client)
    assert bob.post("/api/invites/accept", json={"token": made["token"]}).status_code == 200
    emails = sorted(m["email"] for m in owner_client.get("/api/workspace").json()["members"])
    assert emails == ["bob@example.com", "owner@example.com"]
    listed = owner_client.get("/api/workspace/invites").json()[0]
    assert listed["status"] == "accepted" and listed["accepted_at"]
    r = owner_client.delete(f"/api/workspace/invites/{made['id']}")
    assert r.status_code == 409 and "Remove the member" in r.json()["error"]["message"]


def test_revoking_twice_is_harmless(owner_client):
    made = _invite(owner_client)
    first = owner_client.delete(f"/api/workspace/invites/{made['id']}").json()
    second = owner_client.delete(f"/api/workspace/invites/{made['id']}")
    assert second.status_code == 200 and second.json()["revoked_at"] == first["revoked_at"]


def test_unknown_invite_is_404(owner_client):
    r = owner_client.delete("/api/workspace/invites/999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_members_cannot_list_or_revoke(app, owner_client, bob):
    made = _invite(owner_client)
    assert bob.post("/api/invites/accept", json={"token": made["token"]}).status_code == 200
    other = _invite(owner_client, "carol@example.com")
    assert bob.get("/api/workspace/invites").status_code == 403
    r = bob.delete(f"/api/workspace/invites/{other['id']}")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
    assert owner_client.get("/api/workspace/invites?status=valid").json()[0]["id"] == other["id"]


def test_admins_can_list_and_revoke(app, owner_client, bob):
    made = _invite(owner_client, role="admin")
    assert bob.post("/api/invites/accept", json={"token": made["token"]}).status_code == 200
    other = _invite(owner_client, "carol@example.com")
    assert len(bob.get("/api/workspace/invites").json()) == 2
    assert bob.delete(f"/api/workspace/invites/{other['id']}").json()["status"] == "revoked"


def test_revoking_is_recorded_in_the_audit_log(app, owner_client):
    from sqlalchemy import select

    from app.models import AuditLogEntry

    made = _invite(owner_client)
    owner_client.delete(f"/api/workspace/invites/{made['id']}")
    with app.state.db.SessionLocal() as s:
        rows = s.scalars(select(AuditLogEntry).where(AuditLogEntry.entity == "workspace_invites")).all()
    assert [r.action for r in rows][-1] == "update"
