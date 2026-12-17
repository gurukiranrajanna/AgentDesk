"""AD-39: owner, admin and member roles. Members do the everyday work; approvals, agent and flow edits and
running the workspace need an owner or admin; only owners change roles."""
import pytest
from fastapi.testclient import TestClient

from app.permissions import ALLOWED, permissions_for

PEOPLE = {
    "admin": {"email": "ada@example.com", "password": "ada has a long password"},
    "member": {"email": "max@example.com", "password": "max has a long password"},
}


def _join(app, owner_client, role: str) -> TestClient:
    creds = PEOPLE[role]
    token = owner_client.post("/api/workspace/invites", json={"email": creds["email"], "role": role}).json()["token"]
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    r = c.post("/api/auth/signup", json={**creds, "invite_token": token})
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


@pytest.fixture
def team(app, owner_client):
    admin, member = _join(app, owner_client, "admin"), _join(app, owner_client, "member")
    with admin, member:
        yield {"owner": owner_client, "admin": admin, "member": member}


@pytest.fixture
def project(owner_client):
    return owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]


def _ids(c):
    return {m["email"]: m["user_id"] for m in c.get("/api/workspace").json()["members"]}


def _pending_artifact_approval(c, pid) -> int:
    art = c.post(f"/api/projects/{pid}/artifacts", json={"title": "Spec", "content": "v1"}).json()
    assert c.post(f"/api/projects/{pid}/artifacts/{art['id']}/state", json={"state": "reviewed"}).status_code == 200
    r = c.post(f"/api/projects/{pid}/artifacts/{art['id']}/state", json={"state": "approved"})
    assert r.status_code == 202, r.text
    return r.json()["approval_id"]


def test_a_member_cannot_approve_an_artifact(team, project):
    member = team["member"]
    approval = _pending_artifact_approval(member, project)  # a member may ask for sign-off
    r = member.post(f"/api/approvals/{approval}/approve")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden" and "Your role here is member" in r.json()["error"]["message"]
    assert member.post(f"/api/approvals/{approval}/reject").status_code == 403
    assert team["admin"].post(f"/api/approvals/{approval}/approve").status_code == 200


def test_owners_and_admins_can_approve(team, project):
    for who in ("owner", "admin"):
        approval = _pending_artifact_approval(team[who], project)
        assert team[who].post(f"/api/approvals/{approval}/approve").status_code == 200


def test_a_member_cannot_change_agents(team, project):
    owner, member = team["owner"], team["member"]
    agent = owner.post(f"/api/projects/{project}/agents", json={"name": "CEO", "handle": "ceo"}).json()
    assert member.post(f"/api/projects/{project}/agents", json={"name": "CTO", "handle": "cto"}).status_code == 403
    assert member.patch(f"/api/projects/{project}/agents/{agent['id']}", json={"name": "Boss"}).status_code == 403
    assert member.delete(f"/api/projects/{project}/agents/{agent['id']}").status_code == 403
    assert member.get(f"/api/projects/{project}/agents").status_code == 200
    assert team["admin"].patch(f"/api/projects/{project}/agents/{agent['id']}", json={"name": "Boss"}).status_code == 200


def test_a_member_does_the_everyday_work(team, project):
    member = team["member"]
    assert member.post(f"/api/projects/{project}/messages", json={"content": "hello"}).status_code == 201
    assert member.post(f"/api/projects/{project}/tasks", json={"title": "Write copy"}).status_code == 201
    assert member.post("/api/projects", json={"name": "Member's project"}).status_code == 201
    assert member.post(f"/api/projects/{project}/memory", json={"content": "Ships on Fridays"}).status_code == 201


def test_a_member_cannot_delete_projects_or_change_settings(team, project):
    member = team["member"]
    assert member.delete(f"/api/projects/{project}").status_code == 403
    assert member.patch("/api/settings", json={"daily_spend_cap_usd": 100}).status_code == 403
    flow = {"name": "standup", "webhook_url": "https://n8n.example.com/x"}
    assert member.post(f"/api/projects/{project}/flows", json=flow).status_code == 403
    assert member.post("/api/backups").status_code == 403
    assert member.post("/api/workspace/invites", json={"email": "z@example.com"}).status_code == 403


def test_admins_run_the_workspace_but_only_owners_change_roles(team):
    admin, owner = team["admin"], team["owner"]
    ids = _ids(owner)
    assert admin.post("/api/workspace/invites", json={"email": "z@example.com"}).status_code == 201
    assert admin.patch("/api/workspace", json={"name": "Renamed"}).status_code == 200
    r = admin.patch(f"/api/workspace/members/{ids['max@example.com']}", json={"role": "admin"})
    assert r.status_code == 403 and "Only an owner" in r.json()["error"]["message"]
    assert admin.post("/api/backups").status_code == 403
    r = owner.patch(f"/api/workspace/members/{ids['max@example.com']}", json={"role": "admin"})
    assert r.status_code == 200
    assert {m["email"]: m["role"] for m in r.json()["members"]}["max@example.com"] == "admin"


def test_a_promoted_member_can_approve_at_once(team, project):
    owner, member = team["owner"], team["member"]
    approval = _pending_artifact_approval(owner, project)
    owner.patch(f"/api/workspace/members/{_ids(owner)['max@example.com']}", json={"role": "admin"})
    assert member.post(f"/api/approvals/{approval}/approve").status_code == 200


def test_a_demoted_admin_loses_the_right_at_once(team, project):
    owner, admin = team["owner"], team["admin"]
    owner.patch(f"/api/workspace/members/{_ids(owner)['ada@example.com']}", json={"role": "member"})
    approval = _pending_artifact_approval(owner, project)
    assert admin.post(f"/api/approvals/{approval}/approve").status_code == 403


def test_a_workspace_always_keeps_an_owner(team):
    owner = team["owner"]
    me = _ids(owner)["owner@example.com"]
    r = owner.patch(f"/api/workspace/members/{me}", json={"role": "admin"})
    assert r.status_code == 409 and "at least one owner" in r.json()["error"]["message"]
    assert owner.delete(f"/api/workspace/members/{me}").status_code == 409
    # With a second owner, the first can step down.
    owner.patch(f"/api/workspace/members/{_ids(owner)['ada@example.com']}", json={"role": "owner"})
    assert owner.patch(f"/api/workspace/members/{me}", json={"role": "admin"}).json()["role"] == "admin"


def test_removing_and_leaving(team, project):
    owner, admin, member = team["owner"], team["admin"], team["member"]
    ids = _ids(owner)
    assert admin.delete(f"/api/workspace/members/{ids['owner@example.com']}").status_code == 403
    assert admin.delete(f"/api/workspace/members/{ids['max@example.com']}").status_code == 204
    assert member.get("/api/projects").json()["error"]["code"] == "no_workspace"
    assert admin.delete(f"/api/workspace/members/{ids['ada@example.com']}").status_code == 204  # leaving
    assert set(_ids(owner)) == {"owner@example.com"}
    assert owner.delete("/api/workspace/members/99999").status_code == 404


def test_the_workspace_says_what_your_role_can_do(team):
    assert set(team["member"].get("/api/workspace").json()["permissions"]) == set()
    assert "approve" in team["admin"].get("/api/workspace").json()["permissions"]
    assert set(team["owner"].get("/api/workspace").json()["permissions"]) == set(ALLOWED)


def test_the_role_table():
    assert permissions_for("member") == []
    assert "change_roles" not in permissions_for("admin") and "run_backups" not in permissions_for("admin")
    assert permissions_for("owner") == list(ALLOWED)
