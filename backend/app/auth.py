"""Authentication dependencies (AD-19), with the current workspace (AD-36)."""
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app import sessions, tenancy
from app.deps import get_db
from app.errors import ApiError
from app.models import User, WorkspaceMember
from app.workspaces import memberships


@dataclass(frozen=True)
class Membership:
    """The signed-in user's place in the workspace they are working in."""

    user: User
    workspace_id: int
    role: str


def current_session(request: Request) -> sessions.SessionData | None:
    secret = request.app.state.settings.session_secret.get_secret_value()
    return sessions.decode(secret, request.cookies.get(sessions.COOKIE_NAME))


def pick_membership(db: Session, user_id: int, wanted: int | None) -> WorkspaceMember | None:
    """The workspace the session asks for if the user is still in it, else their first one."""
    mine = memberships(db, user_id)
    for m in mine:
        if m.workspace_id == wanted:
            return m
    return mine[0] if mine else None


def require_signed_in(request: Request, db: Session = Depends(get_db)) -> User:
    """Any signed-in user, in a workspace or not (to accept an invite or start a workspace)."""
    data = current_session(request)
    user = db.get(User, data.user_id) if data else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    request.state.session = data
    from app import audit

    audit.set_actor(db, user.id)
    return user


def require_owner(request: Request, db: Session = Depends(get_db)) -> User:
    """A signed-in user who is a member of a workspace. The database session is bound to that workspace."""
    data = current_session(request)
    user = db.get(User, data.user_id) if data else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    member = pick_membership(db, user.id, data.workspace_id)
    if member is None:
        raise ApiError(403, "no_workspace", "You're not in a workspace. Ask for an invite, or create a workspace.")
    request.state.session = data
    request.state.membership = Membership(user=user, workspace_id=member.workspace_id, role=member.role)
    # AD-36: queries in this request see this workspace only. AD-74: changes are logged as this user's.
    tenancy.bind(db, user.id, member.workspace_id)
    return user


# V2 name: every signed-in member, not only the owner, passes this check.
require_user = require_owner


def current_membership(request: Request, _: User = Depends(require_owner)) -> Membership:
    return request.state.membership
