"""AD-22: an artifact can be created and moved through its three states."""
import pytest
from sqlalchemy.exc import IntegrityError

from app.artifacts import StateError, move
from app.models import Artifact, Project, Task
from tests.workspace_helpers import workspace_id


def make(session, **kw):
    p = Project(workspace_id=workspace_id(session), name="P")
    session.add(p)
    session.flush()
    a = Artifact(project_id=p.id, title="Spec", **kw)
    session.add(a)
    session.commit()
    return a


def test_created_as_a_draft_doc_and_moved_through_its_states(session):
    a = make(session)
    assert (a.kind, a.state) == ("doc", "draft")
    move(a, "reviewed")
    move(a, "approved")
    session.commit()
    assert session.get(Artifact, a.id).state == "approved"


def test_states_cannot_be_skipped(session):
    a = make(session, kind="code")
    with pytest.raises(StateError):
        move(a, "approved")


def test_kind_and_state_are_checked_by_the_database(session):
    with pytest.raises(IntegrityError):
        make(session, kind="image")
    session.rollback()
    with pytest.raises(IntegrityError):
        make(session, state="shipped")


def test_artifact_belongs_to_at_most_one_task(session):
    a = make(session)
    t = Task(project_id=a.project_id, title="T")
    session.add(t)
    session.flush()
    a.task_id = t.id
    session.commit()
    session.delete(t)
    session.commit()
    session.refresh(a)
    assert a.task_id is None
