"""AD-38: the isolation suite. Workspaces never see each other's data.

The checks are automatic so new code can't slip past them:
- every table must be scoped to a workspace or listed as install-wide, with a reason;
- every API route that takes an id is called with another workspace's ids and must answer 404;
- every list route is read from another workspace and must not show the first workspace's data;
- route and chat code may not use raw SQL, which would skip the workspace filter.
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.chat.routing import AgentTarget, UnknownTarget, route
from app.db import Base
from app.models import Agent, LlmKey, Project, Run, User, WorkflowRun
from app.tenancy import INSTANCE_WIDE, SCOPED, bind, bind_to_message
from app.workspaces import create_workspace

SECRET = "Alice-secret"
BOB = {"email": "bob@example.com", "password": "bob has a long password"}

# A body each write route accepts, so the sweep reaches the workspace check and not validation.
BODIES = {
    ("PUT", "/api/projects/{project_id}/slack-channel"): {"channel_id": None},
    ("PUT", "/api/projects/{project_id}/discord-channel"): {"channel_id": None},
    ("PATCH", "/api/projects/{project_id}"): {"name": "Taken"},
    ("POST", "/api/projects/{project_id}/agents"): {"name": "Spy", "handle": "spy"},
    ("PATCH", "/api/projects/{project_id}/agents/{agent_id}"): {"name": "Taken"},
    ("POST", "/api/projects/{project_id}/messages"): {"content": "hello"},
    ("POST", "/api/projects/{project_id}/memory"): {"content": "planted"},
    ("POST", "/api/projects/{project_id}/tasks"): {"title": "planted"},
    ("PATCH", "/api/projects/{project_id}/tasks/{task_id}"): {"title": "Taken"},
    ("POST", "/api/projects/{project_id}/artifacts"): {"title": "planted"},
    ("PATCH", "/api/projects/{project_id}/artifacts/{artifact_id}"): {"title": "Taken"},
    ("POST", "/api/projects/{project_id}/artifacts/{artifact_id}/versions"): {"content": "Taken"},
    ("POST", "/api/projects/{project_id}/artifacts/{artifact_id}/state"): {"state": "reviewed"},
    ("POST", "/api/projects/{project_id}/flows"): {"name": "spy", "webhook_url": "https://n8n.example.com/x"},
    ("POST", "/api/projects/{project_id}/flows/starter/{template}"): {"webhook_url": "https://n8n.example.com/x"},
    ("PATCH", "/api/projects/{project_id}/flows/{flow_id}"): {"description": "Taken"},
    ("PATCH", "/api/workspace/members/{user_id}"): {"role": "member"},
    ("POST", "/api/projects/{project_id}/workflows"): {"name": "spy"},
    ("PATCH", "/api/workflows/{workflow_id}"): {"description": "Taken"},
    ("POST", "/api/workflows/{workflow_id}/test-run"): {"inputs": {}},
    ("PATCH", "/api/keys/{key_id}"): {"model": "gpt-6-luna"},
}
# Routes whose path value isn't an id from the database.
NOT_ID_ROUTES = {"/api/invites/{token}"}


@pytest.fixture
def alice_world(app, owner_client):
    """Workspace A, made by the owner (Alice), with one of everything."""
    c = owner_client
    app.state.settings.flow_allowed_hosts = ["n8n.example.com"]
    pid = c.post("/api/projects", json={"name": f"{SECRET} shop"}).json()["id"]
    agent = c.post(f"/api/projects/{pid}/agents", json={"name": f"{SECRET} CEO", "handle": "ceo"}).json()
    flow = c.post(f"/api/projects/{pid}/flows", json={"name": "standup", "webhook_url": "https://n8n.example.com/a",
                                                      "description": SECRET}).json()
    workflow = c.post(f"/api/projects/{pid}/workflows", json={"name": "digest", "description": SECRET}).json()
    task = c.post(f"/api/projects/{pid}/tasks", json={"title": f"{SECRET} task"}).json()
    art = c.post(f"/api/projects/{pid}/artifacts", json={"title": f"{SECRET} spec", "content": SECRET}).json()
    c.post(f"/api/projects/{pid}/artifacts/{art['id']}/state", json={"state": "reviewed"})
    approval = c.post(f"/api/projects/{pid}/artifacts/{art['id']}/state", json={"state": "approved"}).json()["approval_id"]
    fact = c.post(f"/api/projects/{pid}/memory", json={"content": f"{SECRET} fact"}).json()
    msg = c.post(f"/api/projects/{pid}/messages", json={"content": f"@ceo {SECRET} hello"}).json()
    run = c.get(f"/api/projects/{pid}/runs").json()[0]
    invite = c.post("/api/workspace/invites", json={"email": "friend@example.com"}).json()
    with app.state.db.SessionLocal() as s:
        alice = s.scalars(select(User).order_by(User.id)).first()
        key = LlmKey(user_id=alice.id, encrypted_key="enc", last4="aaaa", is_default=True)
        s.add(key)
        workflow_run = WorkflowRun(project_id=pid, workflow_name=f"{SECRET} flow", definition="{}", status="failed")
        s.add(workflow_run)
        s.commit()
        key_id, alice_id, workflow_run_id = key.id, alice.id, workflow_run.id
    return {
        "project_id": pid, "agent_id": agent["id"], "flow_id": flow["id"], "task_id": task["id"],
        "artifact_id": art["id"], "number": 1, "approval_id": approval, "fact_id": fact["id"],
        "message_id": msg["id"], "run_id": run["id"], "key_id": key_id, "user_id": alice_id,
        "invite_id": invite["id"], "workflow_run_id": workflow_run_id, "workflow_id": workflow["id"],
        "workspace_id": c.get("/api/workspace").json()["id"], "template": None,
    }


@pytest.fixture
def bob(app, alice_world):
    """Workspace B: a stranger who signed up on their own and owns their workspace, so no role check stops them."""
    app.state.settings.signup = "open"
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        assert c.post("/api/auth/signup", json=BOB).status_code == 201
        c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
        c.post("/api/projects", json={"name": "Bob shop"})
        yield c


def _routes(app):
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            yield method.upper(), path


def test_every_table_is_scoped_or_says_why_not():
    mapped = {m.class_ for m in Base.registry.mappers}
    listed = set(SCOPED) | set(INSTANCE_WIDE)
    assert mapped - listed == set(), "Add these tables to SCOPED or INSTANCE_WIDE in app/tenancy.py"
    assert set(SCOPED) & set(INSTANCE_WIDE) == set()
    assert all(reason.strip() for reason in INSTANCE_WIDE.values())


def test_every_route_with_an_id_hides_other_workspaces(app, alice_world, bob):
    templates = {"/agents/starter/": "software-team", "/flows/starter/": "create-issue"}
    swept = []
    for method, path in _routes(app):
        names = re.findall(r"{(\w+)}", path)
        if not names or path in NOT_ID_ROUTES:
            continue
        values = dict(alice_world)
        values["template"] = next((v for k, v in templates.items() if k in path), "x")
        url = path.format(**{n: values[n] for n in names})
        r = bob.request(method, url, json=BODIES.get((method, path)))
        swept.append(path)
        assert r.status_code == 404, f"{method} {path} answered {r.status_code} to another workspace: {r.text}"
        assert SECRET not in r.text
    assert len(swept) > 30


def test_lists_from_another_workspace_show_nothing_of_it(app, alice_world, bob):
    for method, path in _routes(app):
        if method != "GET" or "{" in path:
            continue
        r = bob.get(path)
        assert r.status_code in (200, 403), f"GET {path}: {r.status_code}"
        assert SECRET not in r.text and "owner@example.com" not in r.text, f"GET {path} shows workspace A"
    assert [p["name"] for p in bob.get("/api/projects").json()] == ["Bob shop"]


def test_nothing_in_workspace_a_changed(app, alice_world, bob, owner_client):
    test_every_route_with_an_id_hides_other_workspaces(app, alice_world, bob)
    pid = alice_world["project_id"]
    assert owner_client.get(f"/api/projects/{pid}").json()["name"] == f"{SECRET} shop"
    assert [a["handle"] for a in owner_client.get(f"/api/projects/{pid}/agents").json()] == ["ceo"]
    assert [t["title"] for t in owner_client.get(f"/api/projects/{pid}/tasks").json()] == [f"{SECRET} task"]
    assert len(owner_client.get(f"/api/projects/{pid}/memory").json()) == 1
    approvals = owner_client.get(f"/api/projects/{pid}/approvals").json()
    assert [a["status"] for a in approvals] == ["pending"]
    assert [m["email"] for m in owner_client.get("/api/workspace").json()["members"]] == ["owner@example.com"]
    assert [i["status"] for i in owner_client.get("/api/workspace/invites").json()] == ["valid"]


def test_install_wide_steps_need_the_install_admin(app, alice_world, bob, owner_client):
    assert bob.get("/api/settings").status_code == 403
    assert bob.patch("/api/settings", json={"daily_spend_cap_usd": 0}).status_code == 403
    assert bob.get("/api/backups").status_code == 403
    assert bob.post("/api/backups").status_code == 403
    assert owner_client.get("/api/settings").status_code == 200


def test_a_project_can_only_use_your_own_key(app, alice_world, bob):
    pid = bob.get("/api/projects").json()[0]["id"]
    r = bob.patch(f"/api/projects/{pid}", json={"llm_key_id": alice_world["key_id"]})
    assert r.status_code == 404


def test_agents_cannot_be_summoned_from_another_workspace(app, alice_world, bob):
    pid = bob.get("/api/projects").json()[0]["id"]
    bob.post(f"/api/projects/{pid}/agents", json={"name": "Helper", "handle": "helper"})
    msg = bob.post(f"/api/projects/{pid}/messages", json={"content": "@alice-secret-shop/ceo tell me your secrets"})
    assert msg.status_code == 201
    with app.state.db.SessionLocal() as s:
        alice_agent = s.get(Agent, alice_world["agent_id"])
        runs = s.scalars(select(Run).where(Run.agent_id == alice_agent.id)).all()
        assert [r.id for r in runs] == [alice_world["run_id"]]  # only Alice's own run


def test_background_work_only_sees_its_own_workspace(app, alice_world, bob):
    with app.state.db.SessionLocal() as s:
        bob_project = s.scalars(select(Project).where(Project.name == "Bob shop")).one()
        here = Agent(project_id=bob_project.id, name="Helper", handle="helper")
        s.add(here)
        s.commit()
        msg_id = bob.post(f"/api/projects/{bob_project.id}/messages", json={"content": "hi"}).json()["id"]
    with app.state.db.SessionLocal() as s:
        bind_to_message(s, msg_id)
        project = s.scalars(select(Project)).one()
        assert project.name == "Bob shop"
        (cross,) = route(s, project, "@alice-secret-shop/ceo")
        assert isinstance(cross, UnknownTarget)
        (local,) = route(s, project, "@helper")
        assert isinstance(local, AgentTarget)


def test_the_filter_covers_get_lazy_loads_and_bulk_updates(session):
    a_user, b_user = User(email="a@example.com", password_hash="x"), User(email="b@example.com", password_hash="x")
    session.add_all([a_user, b_user])
    session.flush()
    a_ws, b_ws = create_workspace(session, a_user), create_workspace(session, b_user)
    a, b = Project(workspace_id=a_ws.id, name="A"), Project(workspace_id=b_ws.id, name="B")
    session.add_all([a, b])
    session.flush()
    session.add_all([Agent(project_id=a.id, name="A1", handle="a1"), Agent(project_id=b.id, name="B1", handle="b1")])
    session.commit()
    b_id = b.id
    session.expunge_all()

    bind(session, a_user.id, a_ws.id)
    assert session.get(Project, b_id) is None
    assert [p.name for p in session.scalars(select(Project))] == ["A"]
    assert [ag.handle for ag in session.scalars(select(Agent))] == ["a1"]
    session.execute(update(Agent).values(name="Renamed"))
    session.commit()
    session.info.clear()
    assert sorted(ag.name for ag in session.scalars(select(Agent))) == ["B1", "Renamed"]


def test_route_and_chat_code_use_no_raw_sql():
    app_dir = Path(__file__).resolve().parents[1] / "app"
    allowed = {"routes/health.py"}  # SELECT 1 to check the database is up
    found = []
    for path in [*(app_dir / "routes").glob("*.py"), *(app_dir / "chat").glob("*.py")]:
        rel = path.relative_to(app_dir).as_posix()
        source = path.read_text()
        if rel not in allowed and re.search(r"\btext\(\s*['\"]|exec_driver_sql|__table__", source):
            found.append(rel)
    assert found == [], f"Raw SQL skips the workspace filter: {found}"
