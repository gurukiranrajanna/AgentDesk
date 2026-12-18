"""Owner authentication dependencies (AD-19)."""
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app import audit, sessions
from app.deps import get_db
from app.errors import ApiError
from app.models import User
from app.workspaces import memberships


def current_session(request: Request) -> sessions.SessionData | None:
    secret = request.app.state.settings.session_secret.get_secret_value()
    return sessions.decode(secret, request.cookies.get(sessions.COOKIE_NAME))


def require_owner(request: Request, db: Session = Depends(get_db)) -> User:
    data = current_session(request)
    user = db.get(User, data.user_id) if data else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    request.state.session = data
    # AD-74: changes in this request are logged as this user's, in their workspace.
    mine = memberships(db, user.id)
    audit.set_actor(db, user.id, mine[0].workspace_id if mine else None)
    return user
