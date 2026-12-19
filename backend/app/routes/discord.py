"""Discord connection for a workspace (AD-156), in place of WhatsApp.

Whoever runs AgentDesk makes one Discord application with a bot and gives its details to the server
(AGENTDESK_DISCORD_ settings). An owner or admin then adds the bot to their Discord server with Discord's
own invite page, and picks that server here. AgentDesk registers the /agentdesk command there, and channels
can be linked to projects. Discord sends each use of the command to /api/discord/interactions, signed with
the application's key.
"""
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Membership, current_membership, require_owner
from app.config import Settings, discord_configured
from app.deps import get_db
from app.discord import commands, routing, verify
from app.discord import interactions as discord_interactions
from app.discord.client import DiscordClient, DiscordError
from app.errors import ApiError, conflict
from app.models import DiscordChannel, DiscordInstall, DiscordMember
from app.permissions import can, require
from app.routes.projects import get_project
from app.schemas import (
    DiscordChannelChoice,
    DiscordChannelOut,
    DiscordLinkCodeOut,
    DiscordLinkOut,
    DiscordMeOut,
    DiscordServerChoice,
    DiscordServerOut,
    DiscordStatus,
)

log = logging.getLogger(__name__)

router = APIRouter(tags=["discord"])

TEXT_CHANNELS = (0, 5)  # Discord channel types: text and announcement


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def client(state) -> DiscordClient:
    token = state.settings.discord_bot_token
    return DiscordClient(token.get_secret_value() if token else "", transport=getattr(state, "discord_transport", None))


def current_install(db: Session) -> DiscordInstall | None:
    """The bound workspace's Discord server, if it has one."""
    return db.scalars(select(DiscordInstall)).first()


def mark_broken(db: Session, install: DiscordInstall, error: DiscordError) -> None:
    install.status, install.error = "broken", f"Discord answered {error.status} ({error.code})"
    db.commit()


def _not_configured() -> ApiError:
    return ApiError(
        409, "discord_not_configured",
        "Discord isn't set up on this server yet. Set AGENTDESK_PUBLIC_URL and the AGENTDESK_DISCORD_ settings, "
        "then restart AgentDesk.",
    )


def _failed(db: Session, install: DiscordInstall | None, exc: DiscordError) -> ApiError:
    if install is not None and (exc.token_dead or exc.gone):
        mark_broken(db, install, exc)
        return ApiError(409, "discord_broken", "Discord stopped accepting AgentDesk. Connect the server again to fix it.")
    if exc.token_dead:
        return ApiError(409, "discord_bad_token", "Discord didn't accept the bot token set on this server.")
    return ApiError(502, "discord_error", f"Discord didn't answer as expected ({exc.status}). Try again in a moment.")


@router.get("/api/discord", response_model=DiscordStatus, dependencies=[Depends(require_owner)])
def get_status(request: Request, db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    settings = _settings(request)
    configured = discord_configured(settings)
    install = current_install(db)
    base = DiscordStatus(
        configured=configured, connected=install is not None, can_manage=can(m.role, "manage_workspace"),
        invite_url=commands.invite_url(settings.discord_application_id) if configured else "",
    )
    if install is None:
        return base
    return base.model_copy(update={
        "status": install.status, "guild_id": install.guild_id, "guild_name": install.guild_name,
        "error": install.error, "connected_at": install.created_at,
    })


@router.get("/api/discord/servers", response_model=list[DiscordServerOut],
            dependencies=[Depends(require("manage_workspace"))])
def list_servers(request: Request, db: Session = Depends(get_db)):
    """The Discord servers the bot has been added to, so an owner can pick theirs. None until Discord is set up."""
    if not discord_configured(_settings(request)):
        return []
    try:
        guilds = client(request.app.state).call("GET", "/users/@me/guilds")
    except DiscordError as exc:
        raise _failed(db, None, exc) from None
    mine = current_install(db)
    taken = set(db.scalars(select(DiscordInstall.guild_id).execution_options(unscoped=True)).all())
    if mine is not None:
        taken.discard(mine.guild_id)
    return sorted(
        (DiscordServerOut(id=str(g["id"]), name=str(g.get("name") or ""), taken=str(g["id"]) in taken) for g in guilds),
        key=lambda g: g.name.lower(),
    )


@router.put("/api/discord/server", response_model=DiscordStatus)
def connect(body: DiscordServerChoice, request: Request, db: Session = Depends(get_db),
            m: Membership = Depends(require("manage_workspace"))):
    """Connect a Discord server the bot is in, and add the /agentdesk command there."""
    settings = _settings(request)
    if not discord_configured(settings):
        raise _not_configured()
    other = db.scalar(select(DiscordInstall).where(
        DiscordInstall.guild_id == body.guild_id, DiscordInstall.workspace_id != m.workspace_id
    ).execution_options(unscoped=True))
    if other is not None:  # one AgentDesk workspace per Discord server, so a command has one place to go
        raise conflict("That Discord server is already connected to another AgentDesk workspace.")
    discord = client(request.app.state)
    try:
        guild = discord.call("GET", f"/guilds/{body.guild_id}")
        commands.register(discord, settings.discord_application_id, body.guild_id)
    except DiscordError as exc:
        if exc.gone:
            raise ApiError(422, "validation_error", "The AgentDesk bot isn't in that Discord server. Add it first.",
                           [{"field": "guild_id", "message": "Add the bot to the server, then pick it."}]) from None
        raise _failed(db, None, exc) from None
    install = current_install(db)
    if install is not None and install.guild_id != body.guild_id:
        db.delete(install)  # a different server: its channel links don't carry over
        db.flush()
        install = None
    install = install or DiscordInstall(workspace_id=m.workspace_id)
    install.guild_id = body.guild_id
    install.guild_name = str(guild.get("name") or "")[:120]
    install.status, install.error = "active", ""
    install.installed_by_user_id = m.user.id
    db.add(install)
    db.commit()
    return get_status(request, db, m)


@router.delete("/api/discord", status_code=204, dependencies=[Depends(require("manage_workspace"))])
def disconnect(request: Request, db: Session = Depends(get_db)):
    install = current_install(db)
    if install is None:
        return Response(status_code=204)
    try:  # take the /agentdesk command off the server; the bot itself stays until someone removes it there
        client(request.app.state).call(
            "PUT", f"/applications/{_settings(request).discord_application_id}/guilds/{install.guild_id}/commands",
            json=[],
        )
    except DiscordError as exc:
        log.info("Discord command removal skipped: %s", exc)
    db.delete(install)
    db.commit()
    return Response(status_code=204)


def _active_install(db: Session) -> DiscordInstall:
    install = current_install(db)
    if install is None:
        raise ApiError(409, "discord_not_connected", "Connect Discord first, under Settings > Connections.")
    if install.status != "active":
        raise ApiError(409, "discord_broken", "Discord stopped accepting AgentDesk. Connect the server again to fix it.")
    return install


@router.get("/api/discord/channels", response_model=list[DiscordChannelOut], dependencies=[Depends(require_owner)])
def list_channels(request: Request, db: Session = Depends(get_db)):
    """The connected server's text channels, with the project each is linked to."""
    if current_install(db) is None:
        return []
    install = _active_install(db)
    try:
        found = client(request.app.state).call("GET", f"/guilds/{install.guild_id}/channels")
    except DiscordError as exc:
        raise _failed(db, install, exc) from None
    linked = {c.channel_id: c.project_id for c in db.scalars(
        select(DiscordChannel).where(DiscordChannel.install_id == install.id))}
    channels = [c for c in found if c.get("type") in TEXT_CHANNELS]
    return [DiscordChannelOut(id=str(c["id"]), name=str(c.get("name") or ""), project_id=linked.get(str(c["id"])))
            for c in sorted(channels, key=lambda c: (c.get("position") or 0, str(c.get("name") or "")))]


@router.put("/api/projects/{project_id}/discord-channel", response_model=DiscordLinkOut | None,
            dependencies=[Depends(require("manage_workspace"))])
def link_channel(project_id: int, body: DiscordChannelChoice, request: Request, db: Session = Depends(get_db)):
    """Link a Discord channel to the project, or unlink with no channel. /agentdesk there then comes here."""
    get_project(db, project_id)
    install = _active_install(db)
    current = db.scalar(select(DiscordChannel).where(DiscordChannel.project_id == project_id))
    if body.channel_id is None:
        if current is not None:
            db.delete(current)
            db.commit()
        return None
    taken = db.scalar(select(DiscordChannel).where(
        DiscordChannel.install_id == install.id, DiscordChannel.channel_id == body.channel_id,
        DiscordChannel.project_id != project_id,
    ))
    if taken is not None:
        other = get_project(db, taken.project_id)
        raise conflict(f"#{taken.channel_name} is already linked to {other.name}. Unlink it there first.")
    try:
        channel = client(request.app.state).call("GET", f"/channels/{body.channel_id}")
    except DiscordError as exc:
        if exc.gone:
            raise ApiError(422, "validation_error", "Discord has no such channel, or the bot can't see it.",
                           [{"field": "channel_id", "message": "Pick a channel from the list."}]) from None
        raise _failed(db, install, exc) from None
    if str(channel.get("guild_id") or "") != install.guild_id or channel.get("type") not in TEXT_CHANNELS:
        raise ApiError(422, "validation_error", "Pick a text channel in the connected Discord server.",
                       [{"field": "channel_id", "message": "Pick a channel from the list."}])
    link = current or DiscordChannel(install_id=install.id, project_id=project_id)
    link.channel_id, link.channel_name = body.channel_id, str(channel.get("name") or "")[:120]
    db.add(link)
    db.commit()
    return DiscordLinkOut(project_id=project_id, channel_id=link.channel_id, channel_name=link.channel_name)


@router.post("/api/discord/interactions", include_in_schema=False)
async def discord_interaction(request: Request, background: BackgroundTasks):
    """Discord's interactions endpoint: each use of /agentdesk, and Discord checking the address (AD-156).

    Answered at once; the agents' work happens after (AD-157), because Discord waits only three seconds.
    """
    settings = _settings(request)
    if not discord_configured(settings):
        raise ApiError(404, "not_found", "Discord isn't set up on this server.")
    body = await request.body()
    if not verify.is_from_discord(
        settings.discord_public_key, request.headers.get("x-signature-timestamp", ""), body,
        request.headers.get("x-signature-ed25519", ""),
    ):
        raise ApiError(401, "bad_signature", "This request isn't signed by Discord.")
    try:
        payload = json.loads(body)
    except ValueError:
        raise ApiError(400, "bad_request", "Discord sent something that isn't JSON.") from None
    response, later = discord_interactions.handle(request.app.state, payload)
    if later is not None:
        background.add_task(later)
    return JSONResponse(response)


# AD-157: each member links their own Discord account, since Discord doesn't give bots anyone's email.


@router.get("/api/discord/me", response_model=DiscordMeOut)
def my_link(db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    install = current_install(db)
    linked = None if install is None else db.scalar(select(DiscordMember).where(
        DiscordMember.install_id == install.id, DiscordMember.user_id == m.user.id))
    return DiscordMeOut(linked=linked is not None, discord_username=linked.discord_username if linked else "")


@router.post("/api/discord/link-code", response_model=DiscordLinkCodeOut)
def make_link_code(db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    """A code to type as /agentdesk link in the connected Discord server. It works once, for ten minutes."""
    _active_install(db)
    code, expires = routing.new_code(db, m.workspace_id, m.user.id)
    return DiscordLinkCodeOut(code=code, expires_at=expires)


@router.delete("/api/discord/me", status_code=204)
def unlink_me(db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    install = current_install(db)
    if install is not None:
        for row in db.scalars(select(DiscordMember).where(
            DiscordMember.install_id == install.id, DiscordMember.user_id == m.user.id)):
            db.delete(row)
        db.commit()
    return Response(status_code=204)
