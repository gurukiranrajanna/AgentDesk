import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.db import make_engine
from app.models import Agent, Message, Project, Run
from tests.workspace_helpers import workspace_id


def test_fresh_database_has_the_four_core_tables(db_url):
    tables = set(inspect(make_engine(db_url)).get_table_names())
    assert {"projects", "agents", "messages", "runs"} <= tables


def test_handle_is_unique_within_a_project(session):
    p = Project(workspace_id=workspace_id(session), name="Shop")
    session.add(p)
    session.flush()
    session.add_all([Agent(project_id=p.id, name="CEO", handle="ceo"), Agent(project_id=p.id, name="Other", handle="ceo")])
    with pytest.raises(IntegrityError):
        session.flush()


def test_same_handle_allowed_in_different_projects(session):
    a, b = Project(workspace_id=workspace_id(session), name="A"), Project(workspace_id=workspace_id(session), name="B")
    session.add_all([a, b])
    session.flush()
    session.add_all([Agent(project_id=a.id, name="CEO", handle="ceo"), Agent(project_id=b.id, name="CEO", handle="ceo")])
    session.flush()


def test_deleting_a_project_cascades_to_agents_messages_and_runs(session):
    p = Project(workspace_id=workspace_id(session), name="Shop")
    session.add(p)
    session.flush()
    agent = Agent(project_id=p.id, name="CEO", handle="ceo")
    session.add(agent)
    session.flush()
    msg = Message(project_id=p.id, sender_type="user", content="@ceo hi")
    session.add(msg)
    session.flush()
    session.add(Run(message_id=msg.id, agent_id=agent.id, kind="agent", input="hi"))
    session.commit()

    session.delete(p)
    session.commit()
    assert session.query(Agent).count() == 0
    assert session.query(Message).count() == 0
    assert session.query(Run).count() == 0


def test_run_depth_cannot_exceed_three(session):
    p = Project(workspace_id=workspace_id(session), name="Shop")
    session.add(p)
    session.flush()
    msg = Message(project_id=p.id, sender_type="user", content="x")
    session.add(msg)
    session.flush()
    session.add(Run(message_id=msg.id, kind="agent", depth=4))
    with pytest.raises(IntegrityError):
        session.flush()
