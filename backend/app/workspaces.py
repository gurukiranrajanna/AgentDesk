"""Workspaces and their members (AD-74)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, Workspace, WorkspaceMember


def create_workspace(db: Session, owner: User, name: str = "My workspace") -> Workspace:
    """A new workspace, with `owner` as its first member and owner. Not committed."""
    ws = Workspace(name=name, created_by_user_id=owner.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=owner.id, role="owner"))
    db.flush()
    return ws


def memberships(db: Session, user_id: int) -> list[WorkspaceMember]:
    """The user's workspaces, oldest first."""
    return list(db.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == user_id).order_by(WorkspaceMember.id)))
