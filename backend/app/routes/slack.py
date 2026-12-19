"""Slack connection for a workspace (AD-57).

An owner or admin presses Connect, Slack asks them to allow the app, and Slack sends them back to
/api/slack/oauth/callback with a code. AgentDesk swaps the code for a bot token, stores it encrypted and
shows the connection as active in settings.
"""
import json
import logging
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import tenancy
from app.auth import Membership, current_membership, require_owner
from app.config import Settings, slack_configured
from app.deps import get_db
from app.errors import ApiError, conflict
from app.models import SlackChannel, SlackInstall, WorkspaceMember, utcnow
from app.permissions import MANAGERS, can, require
from app.routes.projects import get_project
from app.schemas import (
    SlackChannelChoice,
    SlackChannelOut,
    SlackInstallLink,
    SlackLinkOut,
    SlackNotifyOut,
    SlackStatus,
)
from app.slack import events as slack_events
from app.slack import interactions as slack_interactions
from app.slack import oauth, verify
from app.slack.client import SlackClient, SlackError
from app.slack.sync import mark_broken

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
        notify_channel_id=install.notify_channel_id, notify_channel_name=install.notify_channel_name,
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


# AD-58: messages from Slack, and the channels linked to projects.

MAX_CHANNEL_PAGES = 5


def _active_install(db: Session) -> SlackInstall:
    install = current_install(db)
    if install is None:
        raise ApiError(409, "slack_not_connected", "Connect Slack first, under Settings > Connections.")
    if install.status != "active":
        raise ApiError(409, "slack_broken", "Slack stopped accepting AgentDesk. Connect Slack again to fix it.")
    return install


def _bot(request: Request, db: Session, install: SlackInstall) -> SlackClient:
    return client(request.app.state, bot_token(request.app.state, install))


def _slack_failed(db: Session, install: SlackInstall, exc: SlackError) -> ApiError:
    if exc.token_dead:
        mark_broken(db, install, exc)
        return ApiError(409, "slack_broken", "Slack stopped accepting AgentDesk. Connect Slack again to fix it.")
    return ApiError(502, "slack_error", f"Slack didn't answer as expected ({exc.code}). Try again in a moment.")


@router.post("/api/slack/events", include_in_schema=False)
async def slack_event(request: Request, background: BackgroundTasks):
    """Slack's Events API. Answered at once; the work happens after, because Slack waits only three seconds."""
    settings = _settings(request)
    if not slack_configured(settings):
        raise ApiError(404, "not_found", "Slack isn't set up on this server.")
    body = await request.body()
    if not verify.is_from_slack(
        settings.slack_signing_secret.get_secret_value(), request.headers.get("x-slack-request-timestamp", ""),
        body, request.headers.get("x-slack-signature", ""),
    ):
        raise ApiError(401, "bad_signature", "This request isn't signed by Slack.")
    try:
        payload = json.loads(body)
    except ValueError:
        raise ApiError(400, "bad_request", "Slack sent something that isn't JSON.") from None
    if payload.get("type") == "url_verification":  # Slack checking the address when the app is set up
        return {"challenge": str(payload.get("challenge", ""))}
    if payload.get("type") == "event_callback" and request.app.state.slack_seen.first_time(str(payload.get("event_id", ""))):
        background.add_task(slack_events.handle, request.app.state, payload)
    return Response(status_code=200)


def _join(request: Request, db: Session, install: SlackInstall, channel_id: str) -> tuple[dict, bool]:
    """The channel's details, joining it if it's public. Returns whether the bot is in it."""
    slack = _bot(request, db, install)
    try:
        info = slack.call("conversations.info", params={"channel": channel_id})["channel"]
        in_channel = bool(info.get("is_member"))
        if not in_channel and not info.get("is_private"):
            slack.call("conversations.join", json={"channel": channel_id})  # needed to hear or post there
            in_channel = True
    except SlackError as exc:
        if exc.code == "channel_not_found":
            raise ApiError(422, "validation_error", "Slack has no such channel, or AgentDesk can't see it.",
                           [{"field": "channel_id", "message": "Pick a channel from the list."}]) from None
        raise _slack_failed(db, install, exc) from None
    return info, in_channel


@router.put("/api/slack/notify-channel", response_model=SlackNotifyOut,
            dependencies=[Depends(require("manage_workspace"))])
def set_notify_channel(body: SlackChannelChoice, request: Request, db: Session = Depends(get_db)):
    """AD-61: the channel that hears about new approvals and finished workflow runs. No channel turns it off."""
    install = _active_install(db)
    if body.channel_id is None:
        install.notify_channel_id, install.notify_channel_name, install.notify_since = None, "", None
        db.commit()
        return SlackNotifyOut(channel_id=None, channel_name="")
    info, in_channel = _join(request, db, install, body.channel_id)
    if install.notify_channel_id != body.channel_id:
        install.notify_since = utcnow()  # only what happens from now on, not the history
    install.notify_channel_id = body.channel_id
    install.notify_channel_name = str(info.get("name") or "")[:120]
    db.commit()
    return SlackNotifyOut(channel_id=install.notify_channel_id, channel_name=install.notify_channel_name,
                          bot_in_channel=in_channel)


@router.post("/api/slack/interactions", include_in_schema=False)
async def slack_interaction(request: Request, background: BackgroundTasks):
    """Slack's interactivity endpoint: a button pressed on an approval card (AD-59). Answered at once."""
    settings = _settings(request)
    if not slack_configured(settings):
        raise ApiError(404, "not_found", "Slack isn't set up on this server.")
    body = await request.body()
    if not verify.is_from_slack(
        settings.slack_signing_secret.get_secret_value(), request.headers.get("x-slack-request-timestamp", ""),
        body, request.headers.get("x-slack-signature", ""),
    ):
        raise ApiError(401, "bad_signature", "This request isn't signed by Slack.")
    try:
        payload = json.loads(parse_qs(body.decode()).get("payload", [""])[0])
    except ValueError:
        raise ApiError(400, "bad_request", "Slack sent something that isn't a button press.") from None
    background.add_task(slack_interactions.handle, request.app.state, payload)
    return Response(status_code=200)


@router.get("/api/slack/channels", response_model=list[SlackChannelOut], dependencies=[Depends(require_owner)])
def list_channels(request: Request, db: Session = Depends(get_db)):
    """The Slack workspace's channels AgentDesk can see, with the project each is linked to."""
    if current_install(db) is None:
        return []
    install = _active_install(db)
    linked = {c.channel_id: c.project_id for c in db.scalars(select(SlackChannel).where(SlackChannel.install_id == install.id))}
    found: list[SlackChannelOut] = []
    cursor = ""
    try:
        for _ in range(MAX_CHANNEL_PAGES):
            page = _bot(request, db, install).call("conversations.list", params={
                "types": "public_channel,private_channel", "exclude_archived": "true", "limit": "200", "cursor": cursor,
            })
            for c in page.get("channels", []):
                found.append(SlackChannelOut(
                    id=c["id"], name=c.get("name", ""), is_private=bool(c.get("is_private")), project_id=linked.get(c["id"]),
                ))
            cursor = (page.get("response_metadata") or {}).get("next_cursor") or ""
            if not cursor:
                break
    except SlackError as exc:
        raise _slack_failed(db, install, exc) from None
    return sorted(found, key=lambda c: c.name)


@router.get("/api/slack/links", response_model=list[SlackLinkOut], dependencies=[Depends(require_owner)])
def list_links(db: Session = Depends(get_db)):
    """Which project each linked channel belongs to (projects of this workspace only)."""
    return db.scalars(select(SlackChannel).order_by(SlackChannel.channel_name)).all()


@router.put(
    "/api/projects/{project_id}/slack-channel", response_model=SlackLinkOut | None,
    dependencies=[Depends(require("manage_workspace"))],
)
def link_channel(project_id: int, body: SlackChannelChoice, request: Request, db: Session = Depends(get_db)):
    """Link a Slack channel to the project, or unlink with no channel. Mentions in that channel then come here."""
    get_project(db, project_id)
    install = _active_install(db)
    current = db.scalar(select(SlackChannel).where(SlackChannel.project_id == project_id))
    if body.channel_id is None:
        if current is not None:
            db.delete(current)
            db.commit()
        return None
    taken = db.scalar(select(SlackChannel).where(
        SlackChannel.install_id == install.id, SlackChannel.channel_id == body.channel_id,
        SlackChannel.project_id != project_id,
    ))
    if taken is not None:
        other = get_project(db, taken.project_id)
        raise conflict(f"#{taken.channel_name} is already linked to {other.name}. Unlink it there first.")
    info, in_channel = _join(request, db, install, body.channel_id)
    link = current or SlackChannel(install_id=install.id, project_id=project_id)
    link.channel_id, link.channel_name = body.channel_id, str(info.get("name") or "")[:120]
    db.add(link)
    db.commit()
    return SlackLinkOut(project_id=project_id, channel_id=link.channel_id, channel_name=link.channel_name,
                        bot_in_channel=in_channel)
