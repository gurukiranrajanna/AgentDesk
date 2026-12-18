"""AD-36: projects live in a workspace, people are invited by email, and each person sees only the workspace
they're working in."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from alembic import command
from app.migrations import alembic_config
from app.models import User, Workspace, WorkspaceInvite, WorkspaceMember, utcnow
from app.passwords import hash_password
from app.workspaces import create_workspace, hash_token

BOB = {"email": "bob@example.com", "password": "bob has a long password"}


def _client(app) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1:8000")


def _sign_in(c: TestClient, creds: dict) -> TestClient:
    r = c.post("/api/auth/login", json=creds)
    assert r.status_code == 200, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


def _add_user(app, creds: dict, own_workspace: bool = True) -> int:
    with app.state.db.SessionLocal() as s:
        user = User(email=creds["email"], password_hash=hash_password(creds["password"]))
        s.add(user)
        s.flush()
        if own_workspace:
            create_workspace(s, user, "Bob's place")
        s.commit()
        return user.id


@pytest.fixture
def bob(app, owner_client):
    _add_user(app, BOB)
    with _client(app) as c:
        yield _sign_in(c, BOB)


def _invite(c, email="bob@example.com", role="member"):
    r = c.post("/api/workspace/invites", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


def _names(c):
    return sorted(p["name"] for p in c.get("/api/projects").json())


def test_setup_puts_the_owner_in_one_workspace(owner_client):
    (ws,) = owner_client.get("/api/workspaces").json()
    assert ws["role"] == "owner" and ws["current"] is True
    current = owner_client.get("/api/workspace").json()
    assert current["id"] == ws["id"]
    assert [m["email"] for m in current["members"]] == ["owner@example.com"]


def test_projects_stay_in_their_workspace(owner_client):
    first = owner_client.get("/api/workspace").json()["id"]
    pid = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    second = owner_client.post("/api/workspaces", json={"name": "Side project"}).json()
    assert second["current"] is True
    assert _names(owner_client) == []
    assert owner_client.get(f"/api/projects/{pid}").status_code == 404
    assert owner_client.patch(f"/api/projects/{pid}", json={"name": "Hijacked"}).status_code == 404
    assert owner_client.delete(f"/api/projects/{pid}").status_code == 404
    owner_client.post("/api/projects", json={"name": "Blog"})
    assert _names(owner_client) == ["Blog"]
    assert owner_client.post(f"/api/workspaces/{first}/switch").status_code == 200
    assert _names(owner_client) == ["Shop"]


def test_switching_keeps_the_csrf_token(owner_client):
    before = owner_client.cookies.get("agentdesk_csrf")
    owner_client.post("/api/workspaces", json={"name": "Second"})
    assert owner_client.cookies.get("agentdesk_csrf") == before
    assert owner_client.post("/api/projects", json={"name": "Still allowed"}).status_code == 201


def test_cannot_switch_to_a_workspace_you_are_not_in(app, owner_client, bob):
    bobs = bob.get("/api/workspace").json()["id"]
    assert owner_client.post(f"/api/workspaces/{bobs}/switch").status_code == 404


def test_an_invited_user_sees_only_the_workspace_they_work_in(owner_client, bob):
    owner_client.post("/api/projects", json={"name": "Owner's shop"})
    bob.post("/api/projects", json={"name": "Bob's secret"})
    assert _names(owner_client) == ["Owner's shop"]
    assert _names(bob) == ["Bob's secret"]

    token = _invite(owner_client)["token"]
    joined = bob.post("/api/invites/accept", json={"token": token})
    assert joined.status_code == 200, joined.text
    assert joined.json()["role"] == "member" and joined.json()["current"] is True
    assert _names(bob) == ["Owner's shop"]
    assert _names(owner_client) == ["Owner's shop"]  # the owner never sees Bob's own workspace

    members = owner_client.get("/api/workspace").json()["members"]
    assert {(m["email"], m["role"]) for m in members} == {("owner@example.com", "owner"), ("bob@example.com", "member")}
    assert len(bob.get("/api/workspaces").json()) == 2


def test_someone_with_no_workspace_can_still_accept(app, owner_client):
    _add_user(app, BOB, own_workspace=False)
    token = _invite(owner_client)["token"]
    with _client(app) as c:
        _sign_in(c, BOB)
        assert c.get("/api/projects").json()["error"]["code"] == "no_workspace"
        assert c.post("/api/invites/accept", json={"token": token}).status_code == 200
        assert c.get("/api/projects").status_code == 200


def test_the_preview_works_without_signing_in(app, owner_client):
    token = _invite(owner_client, role="admin")["token"]
    with _client(app) as anon:
        r = anon.get(f"/api/invites/{token}")
        assert r.status_code == 200
        assert r.json() == {"workspace_name": "My workspace", "email": "bob@example.com", "role": "admin", "status": "valid"}
        assert anon.get("/api/invites/not-a-real-token").status_code == 404


def test_only_the_hash_of_the_token_is_kept(app, owner_client):
    made = _invite(owner_client)
    with app.state.db.SessionLocal() as s:
        row = s.get(WorkspaceInvite, made["id"])
        assert row.token_hash == hash_token(made["token"]) and made["token"] not in row.token_hash


def test_an_invite_is_for_one_email_address(app, owner_client, bob):
    token = _invite(owner_client, email="carol@example.com")["token"]
    r = bob.post("/api/invites/accept", json={"token": token})
    assert r.status_code == 409 and "another email" in r.json()["error"]["message"]


def test_an_invite_works_once(owner_client, bob):
    token = _invite(owner_client)["token"]
    assert bob.post("/api/invites/accept", json={"token": token}).status_code == 200
    r = bob.post("/api/invites/accept", json={"token": token})
    assert r.status_code == 409


def test_an_invite_expires_after_seven_days(app, owner_client, bob):
    made = _invite(owner_client)
    with app.state.db.SessionLocal() as s:
        row = s.get(WorkspaceInvite, made["id"])
        assert timedelta(days=6, hours=23) < row.expires_at - row.created_at <= timedelta(days=7)
        row.expires_at = utcnow() - timedelta(minutes=1)
        s.commit()
    assert bob.get(f"/api/invites/{made['token']}").json()["status"] == "expired"
    r = bob.post("/api/invites/accept", json={"token": made["token"]})
    assert r.status_code == 409 and "expired" in r.json()["error"]["message"]


def test_inviting_again_replaces_the_old_invite(owner_client, bob):
    old = _invite(owner_client)["token"]
    new = _invite(owner_client, email="BOB@example.com")["token"]
    assert owner_client.get(f"/api/invites/{old}").json()["status"] == "revoked"
    assert bob.post("/api/invites/accept", json={"token": old}).status_code == 409
    assert bob.post("/api/invites/accept", json={"token": new}).status_code == 200


def test_cannot_invite_someone_already_in_the_workspace(owner_client, bob):
    bob.post("/api/invites/accept", json={"token": _invite(owner_client)["token"]})
    r = owner_client.post("/api/workspace/invites", json={"email": "bob@example.com"})
    assert r.status_code == 409


def test_a_member_cannot_invite_or_rename(owner_client, bob):
    bob.post("/api/invites/accept", json={"token": _invite(owner_client)["token"]})
    assert bob.post("/api/workspace/invites", json={"email": "carol@example.com"}).status_code == 403
    assert bob.patch("/api/workspace", json={"name": "Mine now"}).status_code == 403
    assert owner_client.patch("/api/workspace", json={"name": "Renamed"}).json()["name"] == "Renamed"


def test_owner_role_cannot_be_given_by_invite(owner_client):
    r = owner_client.post("/api/workspace/invites", json={"email": "x@example.com", "role": "owner"})
    assert r.status_code == 422


def test_leaving_a_workspace_falls_back_to_another(app, owner_client, bob):
    bob.post("/api/invites/accept", json={"token": _invite(owner_client)["token"]})
    with app.state.db.SessionLocal() as s:
        owner_ws = s.scalars(select(Workspace).where(Workspace.name == "My workspace")).one()
        s.execute(WorkspaceMember.__table__.delete().where(WorkspaceMember.workspace_id == owner_ws.id)
                  .where(WorkspaceMember.user_id != owner_ws.created_by_user_id))
        s.commit()
    assert _names(bob) == []  # back in Bob's own workspace, not the one he left
    assert bob.get("/api/workspace").json()["name"] == "Bob's place"


def test_migration_puts_existing_projects_in_the_owners_workspace(tmp_path):
    url = f"sqlite:///{tmp_path / 'v1.db'}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "0018_workspaces_and_audit")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (email, password_hash, created_at) VALUES ('o@example.com', 'x', '2026-12-01')"))
        conn.execute(text("INSERT INTO workspaces (name, created_at) VALUES ('My workspace', '2026-12-01')"))
        conn.execute(text("INSERT INTO projects (name, description, created_at) VALUES ('Old shop', '', '2026-12-01')"))
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        ws = conn.execute(text("SELECT id FROM workspaces")).scalar_one()
        assert conn.execute(text("SELECT workspace_id FROM projects")).scalar_one() == ws
