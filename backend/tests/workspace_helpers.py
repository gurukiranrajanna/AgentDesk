"""AD-36: every project belongs to a workspace, so tests that make projects by hand need one."""
from sqlalchemy import select

from app.models import Workspace


def workspace_id(session) -> int:
    """The first workspace in the database (the owner's, once setup has run), or a new one."""
    ws = session.scalars(select(Workspace).order_by(Workspace.id)).first()
    if ws is None:
        ws = Workspace(name="Test workspace")
        session.add(ws)
        session.flush()
    return ws.id
