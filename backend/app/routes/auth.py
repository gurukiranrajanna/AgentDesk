"""Owner login, logout and first-run setup (AD-19). V1 has exactly one owner account."""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, sessions
from app.auth import current_session, require_signed_in
from app.csrf import CSRF_COOKIE
from app.deps import get_db
from app.errors import ApiError
from app.models import User
from app.passwords import hash_password, verify_password
from app.schemas import AuthStatus, Credentials, Me, OwnerSetup
from app.workspaces import create_workspace

router = APIRouter(prefix="/api/auth", tags=["auth"])


def write_session(request: Request, response: Response, data: sessions.SessionData) -> None:
    secret = request.app.state.settings.session_secret.get_secret_value()
    response.set_cookie(
        sessions.COOKIE_NAME,
        sessions.encode(secret, data),
        max_age=sessions.MAX_AGE_SECONDS,
        httponly=True,
        samesite="strict",
        secure=False,  # V1 is plain http on 127.0.0.1
        path="/",
    )
    # Readable by the web app so it can echo the token in X-CSRF-Token (AD-81).
    response.set_cookie(
        CSRF_COOKIE, data.csrf, max_age=sessions.MAX_AGE_SECONDS, httponly=False, samesite="strict", path="/"
    )


def switch_workspace(request: Request, response: Response, workspace_id: int) -> None:
    """Keep the session (and its CSRF token) but work in another workspace from now on (AD-36)."""
    data = request.state.session
    write_session(request, response, sessions.SessionData(data.user_id, data.issued_at, data.csrf, workspace_id))


def _start_session(request: Request, response: Response, user: User, workspace_id: int | None = None) -> None:
    write_session(request, response, sessions.new_session(user.id, workspace_id))


def _owner_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User))


@router.get("/status", response_model=AuthStatus)
def status(request: Request, db: Session = Depends(get_db)):
    data = current_session(request)
    return AuthStatus(
        setup_needed=_owner_count(db) == 0,
        signed_in=bool(data and db.get(User, data.user_id)),
    )


@router.post("/setup", response_model=Me, status_code=201)
def setup(body: OwnerSetup, request: Request, response: Response, db: Session = Depends(get_db)):
    """Create the one owner account. Works only while no account exists."""
    if _owner_count(db) > 0:
        raise ApiError(409, "owner_exists", "The owner account already exists. Sign in instead.")
    user = User(email=body.email.lower(), password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    audit.set_actor(db, user.id)
    ws = create_workspace(db, user)  # AD-74: the owner's data lives in a workspace of their own
    db.commit()
    _start_session(request, response, user, ws.id)
    return user


@router.post("/login", response_model=Me)
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter = request.app.state.login_limiter
    key = request.client.host if request.client else "local"
    wait = limiter.retry_after(key)
    if wait:
        raise ApiError(
            429, "too_many_attempts", f"Too many failed sign-ins. Try again in {wait // 60 + 1} minutes."
        ).with_headers({"Retry-After": str(wait)})
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        limiter.record_failure(key)
        raise ApiError(401, "bad_credentials", "The email or password is wrong.")
    limiter.record_success(key)
    _start_session(request, response, user)
    return user


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(sessions.COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/me", response_model=Me)
def me(user: User = Depends(require_signed_in)):
    return user
