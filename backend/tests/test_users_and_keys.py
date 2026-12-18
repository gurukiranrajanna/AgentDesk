import pytest
from sqlalchemy.exc import IntegrityError

from app.keys import key_for_project
from app.models import LlmKey, Project, User
from app.workspaces import create_workspace
from tests.workspace_helpers import workspace_id


def _user(session):
    u = User(email="owner@example.com", password_hash="x")
    session.add(u)
    session.flush()
    return u


def test_email_is_unique(session):
    _user(session)
    session.add(User(email="owner@example.com", password_hash="y"))
    with pytest.raises(IntegrityError):
        session.flush()


def test_project_with_no_override_uses_the_workspace_owners_default_key(session):
    u = _user(session)
    ws = create_workspace(session, u)
    default = LlmKey(user_id=u.id, encrypted_key="enc-a", last4="aaaa", is_default=True)
    other = LlmKey(user_id=u.id, encrypted_key="enc-b", last4="bbbb")
    p = Project(workspace_id=ws.id, name="Shop")
    session.add_all([default, other, p])
    session.flush()
    assert key_for_project(session, p).id == default.id


def test_a_project_never_falls_back_to_another_workspaces_key(session):
    u = _user(session)
    create_workspace(session, u)
    session.add(LlmKey(user_id=u.id, encrypted_key="enc-a", last4="aaaa", is_default=True))
    stranger = User(email="stranger@example.com", password_hash="x")
    session.add(stranger)
    session.flush()
    p = Project(workspace_id=create_workspace(session, stranger).id, name="Theirs")
    session.add(p)
    session.flush()
    assert key_for_project(session, p) is None


def test_project_override_wins_over_the_default(session):
    u = _user(session)
    default = LlmKey(user_id=u.id, encrypted_key="enc-a", last4="aaaa", is_default=True)
    own = LlmKey(user_id=u.id, encrypted_key="enc-b", last4="bbbb")
    session.add_all([default, own])
    session.flush()
    p = Project(workspace_id=workspace_id(session), name="Shop", llm_key_id=own.id)
    session.add(p)
    session.flush()
    assert key_for_project(session, p).id == own.id


def test_deleting_a_key_clears_the_project_link_but_keeps_the_project(session):
    u = _user(session)
    own = LlmKey(user_id=u.id, encrypted_key="enc-b", last4="bbbb")
    session.add(own)
    session.flush()
    p = Project(workspace_id=workspace_id(session), name="Shop", llm_key_id=own.id)
    session.add(p)
    session.commit()
    session.delete(own)
    session.commit()
    session.refresh(p)
    assert p.llm_key_id is None
