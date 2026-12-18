"""AD-74: workspaces, workspace members and the audit log.

Acceptance: a user can belong to a workspace, and every change is written to the audit log.
"""
import json

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from app.migrations import alembic_config
from app.models import AuditLogEntry, Project, User, Workspace, WorkspaceMember
from tests.chat_helpers import KEY, post, setup_team
from tests.conftest import OWNER
from tests.workspace_helpers import workspace_id


def log(app, **filters):
    with app.state.db.SessionLocal() as s:
        q = select(AuditLogEntry).order_by(AuditLogEntry.id)
        for k, v in filters.items():
            q = q.where(getattr(AuditLogEntry, k) == v)
        return list(s.scalars(q))


def owner_and_workspace(app):
    with app.state.db.SessionLocal() as s:
        user = s.scalar(select(User))
        member = s.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id))
        return user.id, member.workspace_id, member.role


def test_setup_gives_the_owner_a_workspace(owner_client, app):
    _, ws_id, role = owner_and_workspace(app)
    assert role == "owner"
    with app.state.db.SessionLocal() as s:
        assert s.get(Workspace, ws_id).name == "My workspace"


def test_a_user_belongs_to_a_workspace_once_with_a_known_role(session):
    user = User(email="a@example.com", password_hash="x")
    ws = Workspace(name="Acme")
    session.add_all([user, ws])
    session.flush()
    session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="admin"))
    session.commit()
    session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="member"))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
    session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="boss"))
    with pytest.raises(IntegrityError):
        session.commit()


def test_deleting_a_workspace_removes_its_members(session):
    user = User(email="a@example.com", password_hash="x")
    ws = Workspace(name="Acme")
    session.add_all([user, ws])
    session.flush()
    session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    session.commit()
    session.delete(ws)
    session.commit()
    assert session.scalars(select(WorkspaceMember)).all() == []
    assert session.get(User, user.id) is not None


def test_create_update_and_delete_are_logged_with_who_and_what(owner_client, app):
    user_id, ws_id, _ = owner_and_workspace(app)
    pid = owner_client.post("/api/projects", json={"name": "Site"}).json()["id"]
    owner_client.patch(f"/api/projects/{pid}", json={"name": "Website"})
    owner_client.delete(f"/api/projects/{pid}")

    entries = log(app, entity="projects", entity_id=str(pid))
    assert [e.action for e in entries] == ["create", "update", "delete"]
    assert all(e.user_id == user_id for e in entries)
    assert all(e.workspace_id == ws_id for e in entries)
    assert "name" in json.loads(entries[0].fields)
    assert json.loads(entries[1].fields) == ["name"]  # only what changed


def test_every_kind_of_change_is_logged(owner_client, app, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@ceo hello")
    owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "Plan"})
    owner_client.post(f"/api/projects/{pid}/artifacts", json={"title": "Spec", "content": "v1"})
    logged = {e.entity for e in log(app)}
    assert {"users", "workspaces", "workspace_members", "projects", "agents", "llm_keys", "messages", "runs",
            "tasks", "artifacts", "artifact_versions"} <= logged
    assert "audit_log" not in logged


def test_agent_work_is_logged_as_agentdesk_not_the_owner(owner_client, app, stub):
    user_id, _, _ = owner_and_workspace(app)
    pid = setup_team(owner_client)
    stub.script("On it.")
    post(owner_client, pid, "@ceo hello")
    created = [e for e in log(app, entity="messages", action="create")]
    by = {e.user_id for e in created}
    assert by == {user_id, None}  # the owner's message, and the agent's reply


def test_the_log_never_holds_values(owner_client, app):
    owner_client.post("/api/keys", json={"api_key": KEY})
    with app.state.db.SessionLocal() as s:
        dumped = " ".join(f"{e.entity} {e.fields} {e.entity_id}" for e in s.scalars(select(AuditLogEntry)))
    assert KEY not in dumped and KEY[-4:] not in dumped
    assert OWNER["password"] not in dumped and OWNER["email"] not in dumped


def test_history_outlives_the_workspace(owner_client, app):
    _, ws_id, _ = owner_and_workspace(app)
    owner_client.post("/api/projects", json={"name": "Site"})
    before = len(log(app))
    with app.state.db.SessionLocal() as s:
        s.delete(s.get(Workspace, ws_id))
        s.commit()
    entries = log(app)
    assert len(entries) >= before
    assert all(e.workspace_id is None for e in entries)


def test_changes_outside_a_request_are_logged_without_a_user(session):
    session.add(Project(workspace_id=workspace_id(session), name="Made by a script"))
    session.commit()
    (entry,) = session.scalars(select(AuditLogEntry).where(AuditLogEntry.entity == "projects")).all()
    assert entry.user_id is None and entry.action == "create"


def test_migration_gives_an_existing_v1_owner_a_workspace(tmp_path):
    url = f"sqlite:///{tmp_path / 'v1.db'}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "0017_flow_send_board")
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO users (email, password_hash, created_at) VALUES ('o@example.com', 'x', '2026-12-01')"))
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT w.name, m.role FROM workspace_members m JOIN workspaces w ON w.id = m.workspace_id")
        ).all()
    assert [tuple(r) for r in rows] == [("My workspace", "owner")]
