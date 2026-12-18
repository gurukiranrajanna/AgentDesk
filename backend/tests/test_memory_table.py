"""AD-70: a stored fact can be read back for its project only."""
from sqlalchemy import select

from app.models import MemoryFact, Message, Project
from tests.workspace_helpers import workspace_id


def test_fact_is_read_back_for_its_project_only(session):
    a, b = Project(workspace_id=workspace_id(session), name="A"), Project(workspace_id=workspace_id(session), name="B")
    session.add_all([a, b])
    session.flush()
    msg = Message(project_id=a.id, sender_type="user", content="We ship on Fridays.")
    session.add(msg)
    session.flush()
    session.add(MemoryFact(project_id=a.id, content="Releases go out on Fridays.", source_message_id=msg.id))
    session.commit()

    facts_a = session.scalars(select(MemoryFact).where(MemoryFact.project_id == a.id)).all()
    facts_b = session.scalars(select(MemoryFact).where(MemoryFact.project_id == b.id)).all()
    assert [f.content for f in facts_a] == ["Releases go out on Fridays."]
    assert facts_a[0].source_message_id == msg.id and facts_a[0].created_at is not None
    assert facts_b == []


def test_deleting_the_source_message_keeps_the_fact(session):
    p = Project(workspace_id=workspace_id(session), name="A")
    session.add(p)
    session.flush()
    msg = Message(project_id=p.id, sender_type="user", content="x")
    session.add(msg)
    session.flush()
    fact = MemoryFact(project_id=p.id, content="keep me", source_message_id=msg.id)
    session.add(fact)
    session.commit()
    session.delete(msg)
    session.commit()
    session.refresh(fact)
    assert fact.source_message_id is None
