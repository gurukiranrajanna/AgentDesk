"""AD-72: flows table; a disabled flow can't be launched."""
import pytest
from sqlalchemy import inspect

from app.flows import FlowUnavailable, launchable
from app.models import Flow, Project
from tests.workspace_helpers import workspace_id


def _project(session):
    p = Project(workspace_id=workspace_id(session), name="P")
    session.add(p)
    session.flush()
    return p


def test_flows_table_has_agreed_columns(session):
    cols = {c["name"] for c in inspect(session.bind).get_columns("flows")}
    assert {"id", "project_id", "name", "webhook_url", "enabled"} <= cols


def test_enabled_flow_launches(session):
    p = _project(session)
    session.add(Flow(project_id=p.id, name="standup", webhook_url="https://n8n.example.com/webhook/a"))
    session.flush()
    assert launchable(session, p.id, "standup").name == "standup"


def test_disabled_flow_cannot_launch(session):
    p = _project(session)
    session.add(Flow(project_id=p.id, name="standup", webhook_url="https://n8n.example.com/webhook/a", enabled=False))
    session.flush()
    with pytest.raises(FlowUnavailable, match="turned off"):
        launchable(session, p.id, "standup")


def test_unknown_flow_cannot_launch(session):
    p = _project(session)
    with pytest.raises(FlowUnavailable, match="no flow"):
        launchable(session, p.id, "nope")


def test_flow_names_unique_per_project(session):
    from sqlalchemy.exc import IntegrityError

    p = _project(session)
    session.add(Flow(project_id=p.id, name="x", webhook_url="https://a.example.com/w"))
    session.add(Flow(project_id=p.id, name="x", webhook_url="https://b.example.com/w"))
    with pytest.raises(IntegrityError):
        session.flush()
