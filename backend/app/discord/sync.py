"""Replies from a project's chat back to Discord (AD-157).

While the chat service answers a message that came from /agentdesk ask, its database session remembers the
request, and every new message in that project joins it: agent replies, handoffs, system notes and approval
notices. Once the answer is done, each such message is posted to Discord in order. The first one replaces
Discord's "thinking..." notice; the rest are follow-ups. Discord lets the interaction's token do this for 15
minutes; after that the bot posts in the channel instead.
"""
import logging

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.discord.client import DiscordClient, DiscordError
from app.models import Agent, DiscordInstall, DiscordRequest, Message, User

log = logging.getLogger(__name__)

REQUEST_KEY = "discord_request"  # session.info: (request id, project id) while a request's message is handled
COMMAND = "command"  # discord_message_id of the message the command itself made: never posted back
FAILED = "failed"  # discord_message_id of a message Discord wouldn't take, so it isn't tried again
MAX_TEXT = 2000  # Discord's limit for one message
NO_PINGS = {"parse": []}  # an agent's text never pings @everyone, roles or people


def client(state) -> DiscordClient:
    token = state.settings.discord_bot_token
    return DiscordClient(token.get_secret_value() if token else "", transport=getattr(state, "discord_transport", None))


def follow_request(db: Session, message_id: int) -> int | None:
    """Before the chat service handles a message: if it came from Discord, new messages join its request."""
    row = db.execute(select(Message.discord_request_id, Message.project_id).where(Message.id == message_id)).first()
    if row is None or row.discord_request_id is None:
        return None
    db.info[REQUEST_KEY] = (row.discord_request_id, row.project_id)
    return row.discord_request_id


def _join_request(session: Session, _context, _instances) -> None:
    request = session.info.get(REQUEST_KEY)
    if request is None:
        return
    request_id, project_id = request
    for obj in session.new:
        # Only this project's messages: a summoned agent's work in another project stays there (AD-41).
        if isinstance(obj, Message) and obj.discord_request_id is None and obj.project_id == project_id:
            obj.discord_request_id = request_id


_installed = False


def install() -> None:
    global _installed
    if not _installed:
        event.listen(Session, "before_flush", _join_request)
        _installed = True


def chunks(text: str, limit: int = MAX_TEXT) -> list[str]:
    """Text split into Discord-sized pieces, at line breaks where it can."""
    text = text.strip() or "(empty)"
    pieces: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        pieces.append(text[:cut].rstrip())
        text = text[cut:].lstrip("\n")
    pieces.append(text)
    return pieces


def _text(db: Session, message: Message) -> str:
    if message.sender_type == "agent" and message.agent_id:
        agent = db.get(Agent, message.agent_id)
        return f"**{agent.name if agent else 'Agent'}:** {message.content}"
    if message.sender_type == "user":
        user = db.get(User, message.user_id) if message.user_id else None
        who = user.email.split("@")[0] if user else "Someone"
        return f"**{who}** (in AgentDesk): {message.content}"
    if message.approval_id is not None:
        return f"{message.content}\n_Approve or reject it in AgentDesk._"
    return message.content


def _quote(question: str) -> str:
    line = " ".join(question.split())
    return "> " + (line if len(line) <= 300 else line[:300] + "…") + "\n"


class _Sender:
    """Sends one request's pieces: the interaction's webhook while it lasts, then the bot in the channel."""

    def __init__(self, state, db: Session, request: DiscordRequest, install: DiscordInstall):
        self.state, self.db, self.request, self.install = state, db, request, install
        self.app_id = state.settings.discord_application_id
        self.discord = client(state)
        self.webhook_alive = True

    def send(self, content: str) -> str:
        body = {"content": content, "allowed_mentions": NO_PINGS}
        if self.webhook_alive:
            token = self.state.cipher.decrypt(self.request.encrypted_token)
            try:
                if not self.request.answered:
                    sent = self.discord.call("PATCH", f"/webhooks/{self.app_id}/{token}/messages/@original",
                                             json=body, bot=False)
                    self.request.answered = True
                else:
                    sent = self.discord.call("POST", f"/webhooks/{self.app_id}/{token}", json=body, bot=False)
                return str(sent.get("id") or "")
            except DiscordError as exc:
                if not (exc.token_dead or exc.gone):
                    raise
                self.webhook_alive = False  # the 15 minutes are up: the bot posts in the channel from now on
        sent = self.discord.call("POST", f"/channels/{self.request.channel_id}/messages", json=body)
        self.request.answered = True
        return str(sent.get("id") or "")


def post_pending(state, db: Session, request: DiscordRequest) -> int:
    """Post the request's messages that aren't in Discord yet, oldest first. Returns how many went."""
    install = db.get(DiscordInstall, request.install_id)
    if install is None or install.status != "active":
        return 0
    pending = db.scalars(select(Message).where(
        Message.discord_request_id == request.id, Message.discord_message_id.is_(None)
    ).order_by(Message.id)).all()
    sender, sent = _Sender(state, db, request, install), 0
    for message in pending:
        text = _text(db, message)
        if not request.answered:
            text = _quote(request.question) + text
        try:
            ids = [sender.send(piece) for piece in chunks(text)]
            message.discord_message_id = ids[0] or FAILED
            sent += 1
        except DiscordError as exc:
            if exc.token_dead:
                install.status, install.error = "broken", f"Discord answered {exc.status} ({exc.code})"
                db.commit()
                return sent
            log.warning("Discord didn't take message %s: %s", message.id, exc)
            message.discord_message_id = FAILED
        db.commit()
    return sent


NO_REPLY = "No reply came back for this one. Open the project in AgentDesk to see what happened."


def after_dispatch(state, message_id: int) -> None:
    """Once the chat service has answered a Discord message, post what it wrote back to Discord."""
    with state.db.SessionLocal() as db:
        request_id = db.scalar(select(Message.discord_request_id).where(Message.id == message_id))
        request = db.get(DiscordRequest, request_id) if request_id else None
        if request is None:
            return
        post_pending(state, db, request)
        if not request.answered:  # nothing to say: still replace "thinking..." so it doesn't hang there
            install = db.get(DiscordInstall, request.install_id)
            if install is not None and install.status == "active":
                try:
                    _Sender(state, db, request, install).send(_quote(request.question) + NO_REPLY)
                except DiscordError as exc:
                    log.warning("Discord request %s left unanswered: %s", request.id, exc)
                db.commit()
