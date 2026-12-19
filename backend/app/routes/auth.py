"""Sign-up, login, logout and first-run setup.

AD-19 started with one owner account. AD-37 lets more people make accounts: the first account still comes
from setup, and later ones sign up, with an invite unless sign-up is open (`AGENTDESK_SIGNUP=open`).
"""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, sessions
from app.auth import current_session, require_signed_in
from app.config import served_over_https
from app.csrf import CSRF_COOKIE
from app.deps import get_db
from app.errors import ApiError
from app.models import User
from app.passwords import hash_password, verify_password
from app.schemas import AuthStatus, Credentials, Me, OwnerSetup, SignUp
from app.workspaces import accept_invite, create_workspace, find_invite, invite_status

router = APIRouter(prefix="/api/auth", tags=["auth"])


def write_session(request: Request, response: Response, data: sessions.SessionData) -> None:
    secret = request.app.state.settings.session_secret.get_secret_value()
    # AD-66: on an https host the browser only sends the cookies back over https. Locally it's plain http.
    secure = served_over_https(request.app.state.settings, request.url.hostname)
    response.set_cookie(
        sessions.COOKIE_NAME,
        sessions.encode(secret, data),
        max_age=sessions.MAX_AGE_SECONDS,
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )
    # Readable by the web app so it can echo the token in X-CSRF-Token (AD-81).
    response.set_cookie(
        CSRF_COOKIE, data.csrf, max_age=sessions.MAX_AGE_SECONDS, httponly=False, samesite="strict", secure=secure,
        path="/",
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
        signup=request.app.state.settings.signup,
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


def _limit_key(request: Request) -> str:
    """Who is trying: their IP. Behind the Vercel proxy (AD-147) every request comes from Vercel, so its visitor IP."""
    proxied = getattr(request.state, "client_ip", "")
    if proxied:
        return proxied
    return request.client.host if request.client else "local"


def _check_limit(request: Request) -> None:
    wait = request.app.state.login_limiter.retry_after(_limit_key(request))
    if wait:
        raise ApiError(
            429, "too_many_attempts", f"Too many failed attempts. Try again in {wait // 60 + 1} minutes."
        ).with_headers({"Retry-After": str(wait)})


@router.post("/signup", response_model=Me, status_code=201)
def signup(body: SignUp, request: Request, response: Response, db: Session = Depends(get_db)):
    """Make an account (AD-37) and sign in.

    With an invite token for this email address you join that workspace. Without one you get a workspace of
    your own, but only when sign-up is open. Failed attempts count toward the same limit as failed sign-ins.
    """
    _check_limit(request)
    limiter = request.app.state.login_limiter

    def refuse(status: int, code: str, message: str) -> ApiError:
        limiter.record_failure(_limit_key(request))
        return ApiError(status, code, message)

    if _owner_count(db) == 0:
        raise ApiError(409, "setup_needed", "No account exists yet. Use first-run setup to make the owner account.")
    email = body.email.lower()
    invite = None
    if body.invite_token:
        invite = find_invite(db, body.invite_token)
        if invite is None or invite_status(invite) != "valid":
            raise refuse(409, "invite_invalid", "This invite can't be used. Ask for a new one.")
        if invite.email != email:
            raise refuse(409, "invite_invalid", "This invite is for another email address.")
    elif request.app.state.settings.signup != "open":
        raise refuse(403, "invite_required", "You need an invite to make an account here.")
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise refuse(409, "email_taken", "An account with this email already exists. Sign in instead.")

    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    audit.set_actor(db, user.id)
    if invite is not None:
        workspace_id = accept_invite(db, invite, user).workspace_id
    else:
        workspace_id = create_workspace(db, user).id
    db.commit()
    limiter.record_success(_limit_key(request))
    _start_session(request, response, user, workspace_id)
    return user


@router.post("/login", response_model=Me)
def login(body: Credentials, request: Request, response: Response, db: Session = Depends(get_db)):
    _check_limit(request)
    limiter = request.app.state.login_limiter
    key = _limit_key(request)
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
