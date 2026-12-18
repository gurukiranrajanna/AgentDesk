"""AD-71: a pending approval can be changed to approved once and only once."""
import pytest

from app.approvals import AlreadyDecided, decide
from app.models import Approval, Project
from tests.workspace_helpers import workspace_id


def pending(session):
    p = Project(workspace_id=workspace_id(session), name="P")
    session.add(p)
    session.flush()
    a = Approval(project_id=p.id, description="Publish the landing page")
    session.add(a)
    session.commit()
    return a


def test_pending_is_approved_once(session):
    a = pending(session)
    assert a.status == "pending" and a.decided_at is None
    decide(session, a, "approved")
    session.commit()
    assert a.status == "approved" and a.decided_at is not None
    with pytest.raises(AlreadyDecided):
        decide(session, a, "approved")
    with pytest.raises(AlreadyDecided):
        decide(session, a, "rejected")
    assert session.get(Approval, a.id).status == "approved"


def test_a_stale_copy_cannot_decide_again(db_url):
    from app.db import Database

    db = Database(db_url)
    with db.SessionLocal() as s1:
        a = pending(s1)
        aid = a.id
    with db.SessionLocal() as s1, db.SessionLocal() as s2:
        first, second = s1.get(Approval, aid), s2.get(Approval, aid)
        decide(s1, first, "approved")
        s1.commit()
        with pytest.raises(AlreadyDecided):
            decide(s2, second, "rejected")
    with db.SessionLocal() as s:
        assert s.get(Approval, aid).status == "approved"
