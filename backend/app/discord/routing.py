"""/agentdesk ask and /agentdesk link (AD-157).

`/agentdesk ask message:@ceo what's next?` in a channel linked to a project goes into that project's chat as
the member's own message, and the chat service answers it exactly as it answers the web. Discord gets a
"thinking..." answer at once (it waits only three seconds), and the replies replace it when they're ready.

Discord doesn't tell bots anyone's email, so each member links their Discord account once with a code from
Settings > Connections. Roles and summon rules (AD-39, AD-42) then apply to them as on the web.
"""
import hashlib
import re
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import tenancy
from app.chat.mentions import parse_mentions
from app.discord.interactions import note
from app.discord.sync import COMMAND
from app.models import (
    Agent,
    DiscordChannel,
    DiscordInstall,
    DiscordLinkCode,
    DiscordMember,
    DiscordRequest,
    Message,
    User,
    WorkspaceMember,
    utcnow,
)

DEFERRED = 5  # response type: "AgentDesk is thinking...", replaced later
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L, so a code is easy to type
CODE_MINUTES = 10

NOT_LINKED_YET = (
    "Link your Discord account to AgentDesk first: in AgentDesk open Settings > Connections, press "
    "Link my Discord account, then type /agentdesk link here with the code it shows."
)
NOT_A_MEMBER = (
    "Your Discord account is linked to someone who is no longer in this AgentDesk workspace. Ask an owner or "
    "admin for an invite, then link your account again."
)
BAD_CODE = "That code isn't right, or it has expired. Get a new one from Settings > Connections in AgentDesk."


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def normalize(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def new_code(db: Session, workspace_id: int, user_id: int) -> tuple[str, object]:
    """A fresh link code for this member, replacing any earlier one. Returns the code shown to them and when it ends."""
    for old in db.scalars(select(DiscordLinkCode).where(DiscordLinkCode.user_id == user_id)
                          .execution_options(unscoped=True)):
        db.delete(old)
    db.flush()
    raw = "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
    expires = utcnow() + timedelta(minutes=CODE_MINUTES)
    db.add(DiscordLinkCode(workspace_id=workspace_id, user_id=user_id, code_hash=_hash(raw), expires_at=expires))
    db.commit()
    return f"{raw[:4]}-{raw[4:]}", expires


def _option(payload: dict, name: str) -> str:
    for sub in (payload.get("data") or {}).get("options") or []:
        for opt in sub.get("options") or []:
            if opt.get("name") == name:
                return str(opt.get("value") or "")
    return ""


def _discord_user(payload: dict) -> dict:
    return (payload.get("member") or {}).get("user") or payload.get("user") or {}


def link(db: Session, install: DiscordInstall, payload: dict) -> dict:
    """/agentdesk link code:XXXX-XXXX: this Discord account is now that member, in this workspace."""
    who = _discord_user(payload)
    discord_id = str(who.get("id") or "")
    row = db.scalar(select(DiscordLinkCode).where(
        DiscordLinkCode.code_hash == _hash(normalize(_option(payload, "code"))),
        DiscordLinkCode.workspace_id == install.workspace_id,
    ).execution_options(unscoped=True))
    if row is None or row.expires_at <= utcnow() or not discord_id:
        return note(BAD_CODE)
    user_id = row.user_id
    db.delete(row)  # a code works once
    tenancy.bind(db, user_id, install.workspace_id)  # logged as their change
    for old in db.scalars(select(DiscordMember).where(
        DiscordMember.install_id == install.id,
        (DiscordMember.discord_user_id == discord_id) | (DiscordMember.user_id == user_id),
    )):
        db.delete(old)  # one Discord account per member, and one member per Discord account
    db.flush()
    db.add(DiscordMember(install_id=install.id, discord_user_id=discord_id, user_id=user_id,
                         discord_username=str(who.get("username") or "")[:120]))
    db.commit()
    user = db.get(User, user_id)
    return note(f"Linked. Your messages here now come from {user.email if user else 'your account'} in AgentDesk.")


def member_for(db: Session, install: DiscordInstall, discord_id: str) -> User | bool | None:
    """The linked AgentDesk member, None if not linked, False if linked but no longer in the workspace."""
    linked = db.scalar(select(DiscordMember).where(
        DiscordMember.install_id == install.id, DiscordMember.discord_user_id == discord_id
    ).execution_options(unscoped=True))
    if linked is None:
        return None
    still_in = db.scalar(select(WorkspaceMember.id).where(
        WorkspaceMember.workspace_id == install.workspace_id, WorkspaceMember.user_id == linked.user_id
    ))
    return db.get(User, linked.user_id) if still_in else False


_USER_MENTION = re.compile(r"<@!?(\d+)>")
_ROLE_MENTION = re.compile(r"<@&\d+>")
_CHANNEL_MENTION = re.compile(r"<#(\d+)>")


def from_discord(text: str, payload: dict) -> str:
    """Discord's mention codes spelled out, so the chat reads as people wrote it.

    People keep their names but lose the @, so the router doesn't take a person for an agent.
    """
    resolved = (payload.get("data") or {}).get("resolved") or {}
    users = resolved.get("users") or {}
    channels = resolved.get("channels") or {}
    text = _USER_MENTION.sub(lambda m: str((users.get(m.group(1)) or {}).get("username") or "someone"), text)
    text = _ROLE_MENTION.sub("a role", text)
    text = _CHANNEL_MENTION.sub(lambda m: "#" + str((channels.get(m.group(1)) or {}).get("name") or "channel"), text)
    return text.strip()


def ask(state, db: Session, install: DiscordInstall, link_row: DiscordChannel, payload: dict):
    """/agentdesk ask: the member's message into the project's chat. Returns the response and the work after it."""
    user = member_for(db, install, str(_discord_user(payload).get("id") or ""))
    if user is None:
        return note(NOT_LINKED_YET), None
    if user is False:
        return note(NOT_A_MEMBER), None
    content = from_discord(_option(payload, "message"), payload)
    if not parse_mentions(content):
        handles = db.scalars(select(Agent.handle).where(Agent.project_id == link_row.project_id)
                             .execution_options(unscoped=True).order_by(Agent.id)).all()
        names = ", ".join(f"@{h}" for h in handles) or "none yet"
        example = handles[0] if handles else "ceo"
        return note(f"Start with an agent, like /agentdesk ask message:@{example} what's next? "
                    f"Agents in this project: {names}."), None
    interaction_id = str(payload.get("id") or "")
    if db.scalar(select(DiscordRequest.id).where(DiscordRequest.interaction_id == interaction_id)
                 .execution_options(unscoped=True)):
        return note("AgentDesk already has this message."), None
    tenancy.bind(db, user.id, install.workspace_id)  # AD-36, AD-74: their workspace, logged as them
    request = DiscordRequest(
        install_id=install.id, project_id=link_row.project_id, channel_id=link_row.channel_id,
        interaction_id=interaction_id, encrypted_token=state.cipher.encrypt(str(payload.get("token") or "")),
        question=content[:2000],
    )
    db.add(request)
    db.flush()
    message = Message(project_id=link_row.project_id, sender_type="user", content=content[:20000], user_id=user.id,
                      discord_request_id=request.id, discord_message_id=COMMAND)
    db.add(message)
    db.commit()
    message_id = message.id

    def answer() -> None:
        from app.chat.service import dispatch

        state.streams.open(message_id)
        dispatch(state, message_id)  # answers it, then posts the replies back to Discord

    return {"type": DEFERRED}, answer
