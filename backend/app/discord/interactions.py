"""What AgentDesk answers when someone uses /agentdesk in Discord (AD-156, AD-157).

Discord waits three seconds for the answer, so every answer here is quick: a note, or "thinking..." while the
agents work after it (AD-157). Notes go only to the person who used the command (an ephemeral message), so a
channel isn't filled with setup messages.
"""
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DiscordChannel, DiscordInstall, Project

PING, COMMAND = 1, 2  # interaction types
PONG, MESSAGE = 1, 4  # response types
EPHEMERAL = 64  # message flag: only the person who used the command sees it

NOT_CONNECTED = (
    "This Discord server isn't connected to AgentDesk. An owner or admin can connect it under "
    "Settings > Connections in AgentDesk."
)
NOT_LINKED = (
    "This channel isn't linked to an AgentDesk project yet. An owner or admin can link it under "
    "Settings > Connections in AgentDesk."
)


def note(text: str) -> dict:
    return {"type": MESSAGE, "data": {"content": text, "flags": EPHEMERAL, "allowed_mentions": {"parse": []}}}


def install_for_guild(db: Session, guild_id: str) -> DiscordInstall | None:
    if not guild_id:
        return None
    return db.scalar(select(DiscordInstall).where(DiscordInstall.guild_id == guild_id).execution_options(unscoped=True))


def linked_channel(db: Session, install: DiscordInstall, channel_id: str) -> DiscordChannel | None:
    return db.scalar(select(DiscordChannel).where(
        DiscordChannel.install_id == install.id, DiscordChannel.channel_id == channel_id
    ).execution_options(unscoped=True))


def handle(state, payload: dict) -> tuple[dict, Callable[[], None] | None]:
    """The response to one interaction from Discord, and the work to do after answering, if any."""
    if payload.get("type") == PING:  # Discord checking the endpoint when it's saved in the developer portal
        return {"type": PONG}, None
    if payload.get("type") != COMMAND:
        return note("AgentDesk only answers the /agentdesk command."), None
    from app.discord import routing  # routing builds on this module

    sub = next(iter((payload.get("data") or {}).get("options") or []), {}).get("name")
    with state.db.SessionLocal() as db:
        install = install_for_guild(db, str(payload.get("guild_id") or ""))
        if install is None or install.status != "active":
            return note(NOT_CONNECTED), None
        if sub == "link":  # works in any channel: it's about the person, not the project
            return routing.link(db, install, payload), None
        link = linked_channel(db, install, str(payload.get("channel_id") or ""))
        if link is None:
            return note(NOT_LINKED), None
        if sub == "ask":
            return routing.ask(state, db, install, link, payload)
        project = db.get(Project, link.project_id, execution_options={"unscoped": True})
        return note(f"This channel talks to {project.name if project else 'a project'} in AgentDesk."), None
