"""Slack connection for a workspace (AD-57).

An owner or admin presses Connect, Slack asks them to allow the app, and Slack sends them back to
/api/slack/oauth/callback with a code. AgentDesk swaps the code for a bot token, stores it encrypted and
shows the connection as active in settings.
"""
import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import tenancy
from app.auth import Membership, current_membership, require_owner
from app.config import Settings, slack_configured
from app.deps import get_db
from app.errors import ApiError
from app.models import SlackInstall, WorkspaceMember
from app.permissions import MANAGERS, can, require
from app.schemas import SlackInstallLink, SlackStatus
from app.slack import oauth
from app.slack.client import SlackClient, SlackError

log = logging.getLogger(__name__)

router = APIRouter(tags=["slack"])


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def client(state, token: str = "") -> SlackClient:
    return SlackClient(token, transport=getattr(state, "slack_transport", None))


def current_install(db: Session) -> SlackInstall | None:
    """The bound workspace's Slack connection, if it has one."""
    return db.scalars(select(SlackInstall)).first()


def bot_token(state, install: SlackInstall) -> str:
    return state.cipher.decrypt(install.encrypted_token)


def status_of(settings: Settings, install: SlackInstall | None, m: Membership) -> SlackStatus:
    if install is None:
        return SlackStatus(configured=slack_configured(settings), connected=False, can_manage=can(m.role, "manage_workspace"))
    return SlackStatus(
        configured=slack_configured(settings), connected=True, status=install.status, team_name=install.team_name,
        error=install.error, connected_at=install.created_at, can_manage=can(m.role, "manage_workspace"),
    )


@router.get("/api/slack", response_model=SlackStatus, dependencies=[Depends(require_owner)])
def get_status(request: Request, db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    return status_of(_settings(request), current_install(db), m)


@router.post("/api/slack/install", response_model=SlackInstallLink)
def start_install(request: Request, m: Membership = Depends(require("manage_workspace"))):
    """The Slack page to send the browser to. It comes back to the callback below."""
    settings = _settings(request)
    if not slack_configured(settings):
        raise ApiError(
            409, "slack_not_configured",
            "Slack isn't set up on this server yet. Set AGENTDESK_PUBLIC_URL and the AGENTDESK_SLACK_ settings, "
            "then restart AgentDesk.",
        )
    state = oauth.make_state(settings.session_secret.get_secret_value(), m.workspace_id, m.user.id)
    return SlackInstallLink(url=oauth.authorize_url(settings.slack_client_id, settings.public_url, state))


def _back(settings: Settings, result: str) -> RedirectResponse:
    """Back to the connections page in the browser, saying how the install went."""
    base = settings.public_url.rstrip("/") or ""
    return RedirectResponse(f"{base}/settings/connections?{urlencode({'slack': result})}", status_code=303)


@router.get("/api/slack/oauth/callback", include_in_schema=False)
def oauth_callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    settings = _settings(request)
    if not slack_configured(settings):
        return _back(settings, "not_configured")
    started = oauth.read_state(settings.session_secret.get_secret_value(), state)
    if started is None:
        return _back(settings, "expired")  # unsigned, changed or older than ten minutes
    if error or not code:
        return _back(settings, "cancelled")
    member = db.scalar(select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == started.workspace_id, WorkspaceMember.user_id == started.user_id
    ))
    if member is None or member.role not in MANAGERS:
        return _back(settings, "forbidden")  # their role changed since they pressed Connect
    try:
        granted = client(request.app.state).oauth_access(
            settings.slack_client_id, settings.slack_client_secret.get_secret_value(), code,
            oauth.redirect_uri(settings.public_url),
        )
    except SlackError as exc:
        log.warning("Slack install failed: %s", exc.code)
        return _back(settings, "failed")
    team = granted.get("team") or {}
    team_id, token = str(team.get("id") or ""), str(granted.get("access_token") or "")
    if not team_id or not token:
        return _back(settings, "failed")
    # One AgentDesk workspace per Slack workspace, so a message from Slack has one place to go.
    taken = db.scalar(select(SlackInstall).where(
        SlackInstall.team_id == team_id, SlackInstall.workspace_id != started.workspace_id
    ).execution_options(unscoped=True))
    if taken is not None:
        return _back(settings, "taken")
    tenancy.bind(db, started.user_id, started.workspace_id)  # AD-74: the change is logged as theirs
    install = current_install(db) or SlackInstall(workspace_id=started.workspace_id)
    install.team_id = team_id
    install.team_name = str(team.get("name") or "")[:120]
    install.bot_user_id = str(granted.get("bot_user_id") or "")
    install.encrypted_token = request.app.state.cipher.encrypt(token)
    install.scopes = str(granted.get("scope") or "")
    install.status, install.error = "active", ""
    install.installed_by_user_id = started.user_id
    db.add(install)
    db.commit()
    return _back(settings, "connected")


@router.delete("/api/slack", status_code=204, dependencies=[Depends(require("manage_workspace"))])
def disconnect(request: Request, db: Session = Depends(get_db)):
    install = current_install(db)
    if install is None:
        return Response(status_code=204)
    try:
        client(request.app.state, bot_token(request.app.state, install)).revoke()
    except (SlackError, ValueError) as exc:  # already removed in Slack, or a key that no longer decrypts
        log.info("Slack token revoke skipped: %s", exc)
    db.delete(install)
    db.commit()
    return Response(status_code=204)
