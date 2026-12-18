"""Workspaces, their members (AD-74) and invites (AD-36)."""
import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, Workspace, WorkspaceInvite, WorkspaceMember, utcnow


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


# --- Invites (AD-36) ---------------------------------------------------------------------------------

INVITE_DAYS = 7


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_invite(db: Session, workspace_id: int, email: str, role: str, invited_by: int) -> tuple[WorkspaceInvite, str]:
    """A fresh invite and its token. An earlier open invite to the same address is revoked. Not committed."""
    email = email.lower()
    now = utcnow()
    for old in db.scalars(
        select(WorkspaceInvite).where(
            WorkspaceInvite.workspace_id == workspace_id,
            WorkspaceInvite.email == email,
            WorkspaceInvite.accepted_at.is_(None),
            WorkspaceInvite.revoked_at.is_(None),
        )
    ):
        old.revoked_at = now
    token = secrets.token_urlsafe(32)
    invite = WorkspaceInvite(
        workspace_id=workspace_id, email=email, role=role, token_hash=hash_token(token),
        invited_by_user_id=invited_by, expires_at=now + timedelta(days=INVITE_DAYS),
    )
    db.add(invite)
    db.flush()
    return invite, token


def find_invite(db: Session, token: str) -> WorkspaceInvite | None:
    return db.scalar(select(WorkspaceInvite).where(WorkspaceInvite.token_hash == hash_token(token)))


def invite_status(invite: WorkspaceInvite) -> str:
    if invite.revoked_at is not None:
        return "revoked"
    if invite.accepted_at is not None:
        return "accepted"
    if invite.expires_at <= utcnow():
        return "expired"
    return "valid"


def is_member(db: Session, workspace_id: int, user_id: int) -> bool:
    return db.scalar(
        select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id)
    ) is not None


def accept_invite(db: Session, invite: WorkspaceInvite, user: User) -> WorkspaceMember:
    """Join the workspace. Raises ValueError with a reason the user can read. Not committed."""
    status = invite_status(invite)
    if status != "valid":
        raise ValueError(f"This invite can't be used: it was {status}." if status != "expired" else "This invite has expired.")
    if invite.email != user.email.lower():
        raise ValueError("This invite is for another email address. Sign in with the address it was sent to.")
    if is_member(db, invite.workspace_id, user.id):
        raise ValueError("You're already in this workspace.")
    member = WorkspaceMember(workspace_id=invite.workspace_id, user_id=user.id, role=invite.role)
    db.add(member)
    invite.accepted_at = utcnow()
    invite.accepted_by_user_id = user.id
    db.flush()
    return member
