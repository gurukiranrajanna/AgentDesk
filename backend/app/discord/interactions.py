"""What AgentDesk answers when someone uses /agentdesk in Discord (AD-156).

Discord waits three seconds for the answer. Here every answer is quick: where the channel talks to, or
why it doesn't yet. Notes go only to the person who used the command (an ephemeral message), so a channel
isn't filled with setup messages.
"""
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


def handle(state, payload: dict) -> dict:
    """The response to one interaction from Discord."""
    if payload.get("type") == PING:  # Discord checking the endpoint when it's saved in the developer portal
        return {"type": PONG}
    if payload.get("type") != COMMAND:
        return note("AgentDesk only answers the /agentdesk command.")
    with state.db.SessionLocal() as db:
        install = install_for_guild(db, str(payload.get("guild_id") or ""))
        if install is None or install.status != "active":
            return note(NOT_CONNECTED)
        link = linked_channel(db, install, str(payload.get("channel_id") or ""))
        if link is None:
            return note(NOT_LINKED)
        project = db.get(Project, link.project_id, execution_options={"unscoped": True})
        name = project.name if project else "a project"
        return note(f"This channel talks to {name} in AgentDesk.")
