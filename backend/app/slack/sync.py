"""Messages from a project's chat to its Slack threads (AD-58, AD-60).

A message in a Slack thread's conversation that has no Slack timestamp yet hasn't been posted there. After
the chat service answers a message from a thread, every such message is posted in order, and each gets the
timestamp Slack gives it. A message that came from Slack has its timestamp from the start, so it is never
posted back (no echo).

While the chat service works on a thread's message, its database session remembers the thread, and every
new message in that project joins the thread: agent replies, handoffs, system notes and approval cards.
"""
import logging

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.models import Agent, Message, SlackInstall, SlackThread, User
from app.slack.client import SlackClient, SlackError
from app.slack.text import to_slack

log = logging.getLogger(__name__)

THREAD_KEY = "slack_thread"  # session.info: (thread id, project id) while a thread's message is handled
FAILED = "failed"  # slack_ts of a message Slack wouldn't take, so it isn't tried again and again


def client(state, install: SlackInstall) -> SlackClient:
    return SlackClient(state.cipher.decrypt(install.encrypted_token), transport=getattr(state, "slack_transport", None))


def mark_broken(db: Session, install: SlackInstall, error: SlackError) -> None:
    """Slack refused the token: show the connection as needing a reconnect and stop using it."""
    install.status, install.error = "broken", error.code
    db.commit()


def follow_thread(db: Session, message_id: int) -> int | None:
    """Before the chat service handles a message: if it's in a Slack thread, new messages join that thread."""
    row = db.execute(select(Message.slack_thread_id, Message.project_id).where(Message.id == message_id)).first()
    if row is None or row.slack_thread_id is None:
        return None
    db.info[THREAD_KEY] = (row.slack_thread_id, row.project_id)
    return row.slack_thread_id


def _join_thread(session: Session, _context, _instances) -> None:
    thread = session.info.get(THREAD_KEY)
    if thread is None:
        return
    thread_id, project_id = thread
    for obj in session.new:
        # Only this project's messages: a summoned agent's work in another project stays there (AD-41).
        if isinstance(obj, Message) and obj.slack_thread_id is None and obj.project_id == project_id:
            obj.slack_thread_id = thread_id


_installed = False


def install() -> None:
    global _installed
    if not _installed:
        event.listen(Session, "before_flush", _join_thread)
        _installed = True


def _text(db: Session, message: Message) -> tuple[str, str | None]:
    """The Slack text of a chat message, and the name to post it under."""
    body = to_slack(message.content)
    if message.sender_type == "agent" and message.agent_id:
        agent = db.get(Agent, message.agent_id)
        return body, agent.name if agent else None
    if message.sender_type == "user":
        user = db.get(User, message.user_id) if message.user_id else None
        who = user.email.split("@")[0] if user else "Someone"
        return f"*{who}* (in AgentDesk): {body}", None
    return body, None


def post_pending(state, db: Session, thread: SlackThread) -> int:
    """Post the thread's messages that aren't in Slack yet, oldest first. Returns how many went."""
    install = db.get(SlackInstall, thread.install_id)
    if install is None or install.status != "active":
        return 0
    pending = db.scalars(
        select(Message).where(Message.slack_thread_id == thread.id, Message.slack_ts.is_(None)).order_by(Message.id)
    ).all()
    if not pending:
        return 0
    slack, sent = client(state, install), 0
    for message in pending:
        text, username = _text(db, message)
        body = {"channel": thread.channel_id, "thread_ts": thread.thread_ts, "text": text,
                "unfurl_links": False, "unfurl_media": False}
        if username:
            body["username"] = username
        try:
            message.slack_ts = str(slack.call("chat.postMessage", json=body)["ts"])
            sent += 1
        except SlackError as exc:
            if exc.token_dead:
                mark_broken(db, install, exc)
                return sent
            log.warning("Slack didn't take message %s: %s", message.id, exc.code)
            message.slack_ts = FAILED
        db.commit()
    return sent


def after_dispatch(state, message_id: int) -> None:
    """Once the chat service has answered a thread's message, post what it wrote to the thread."""
    with state.db.SessionLocal() as db:
        thread_id = db.scalar(select(Message.slack_thread_id).where(Message.id == message_id))
        thread = db.get(SlackThread, thread_id) if thread_id else None
        if thread is not None:
            post_pending(state, db, thread)
