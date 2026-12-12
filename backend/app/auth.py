"""Owner authentication dependencies (AD-19)."""
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app import sessions
from app.deps import get_db
from app.errors import ApiError
from app.models import User


def current_session(request: Request) -> sessions.SessionData | None:
    secret = request.app.state.settings.session_secret.get_secret_value()
    return sessions.decode(secret, request.cookies.get(sessions.COOKIE_NAME))


def require_owner(request: Request, db: Session = Depends(get_db)) -> User:
    data = current_session(request)
    user = db.get(User, data.user_id) if data else None
    if user is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    request.state.session = data
    return user
