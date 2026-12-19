"""AD-87: deleting a project removes everything it owns, and keeps the owner's keys."""
from sqlalchemy import inspect, select, text

from app.db import Base
from app.models import Agent, LlmKey, Message, Project, Run, User
from tests.workspace_helpers import workspace_id


def _seed(session):
    user = User(email="o@example.com", password_hash="x")
    session.add(user)
    session.flush()
    key = LlmKey(user_id=user.id, encrypted_key="enc", last4="abcd", is_default=False)
    session.add(key)
    session.flush()
    project = Project(workspace_id=workspace_id(session), name="Shop", llm_key_id=key.id)
    session.add(project)
    session.flush()
    agent = Agent(project_id=project.id, name="CEO", handle="ceo")
    session.add(agent)
    session.flush()
    msg = Message(project_id=project.id, sender_type="user", content="@ceo hi")
    session.add(msg)
    session.flush()
    session.add(Run(message_id=msg.id, agent_id=agent.id))
    session.commit()
    return project, key


def orphan_counts(session) -> dict[str, int]:
    """Rows whose foreign key points at a row that no longer exists, per table."""
    counts = {}
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            col, target = fk.parent, fk.column
            q = text(
                f"SELECT COUNT(*) FROM {table.name} t WHERE t.{col.name} IS NOT NULL "
                f"AND NOT EXISTS (SELECT 1 FROM {target.table.name} r WHERE r.{target.name} = t.{col.name})"
            )
            n = session.execute(q).scalar()
            if n:
                counts[f"{table.name}.{col.name}"] = n
    return counts


def test_delete_via_api_leaves_no_orphans_and_keeps_keys(owner_client, app):
    db = app.state.db
    with db.SessionLocal() as s:
        project, key = _seed(s)
        pid, kid = project.id, key.id
    assert owner_client.delete(f"/api/projects/{pid}").status_code == 204
    with db.SessionLocal() as s:
        assert orphan_counts(s) == {}
        assert s.get(LlmKey, kid) is not None
        for table in Base.metadata.sorted_tables:
            if "project_id" in table.c:
                assert s.execute(select(table).where(table.c.project_id == pid)).first() is None, table.name
        assert s.scalar(select(Run.id)) is None


# Logs that name two projects and must still read after one is deleted keep their rows (AD-44).
KEPT_LOGS = {"summons"}


def test_every_project_child_table_cascades(db_url):
    """Any table that points at projects must delete its rows with the project."""
    from app.db import make_engine

    insp = inspect(make_engine(db_url))
    for table in insp.get_table_names():
        if table in KEPT_LOGS:
            continue
        for fk in insp.get_foreign_keys(table):
            if fk["referred_table"] == "projects":
                assert fk["options"].get("ondelete") == "CASCADE", table
