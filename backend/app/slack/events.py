"""Slack messages to the same router as the web chat (AD-58).

When someone mentions @AgentDesk in a channel linked to a project, their message goes into that project's
chat as theirs, the chat service answers it exactly as it answers the web, and the replies are posted in a
thread under their message. They are matched to an AgentDesk member by the email on their Slack profile,
so roles and summon rules (AD-39, AD-42) apply to them as on the web.
"""
import logging
import threading
from collections import OrderedDict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import tenancy
from app.chat.mentions import parse_mentions
from app.models import Agent, Message, SlackChannel, SlackInstall, SlackThread, User, WorkspaceMember
from app.slack.client import SlackError
from app.slack.sync import client, mark_broken
from app.slack.text import from_slack

log = logging.getLogger(__name__)

NOT_LINKED = (
    "This channel isn't linked to an AgentDesk project yet. An owner or admin can link it under "
    "Settings > Connections in AgentDesk."
)
NOT_A_MEMBER = (
    "I couldn't match your Slack account to a member of this AgentDesk workspace. AgentDesk matches people "
    "by the email on their Slack profile, so ask an owner or admin to invite that email."
)


class SeenEvents:
    """Slack sends an event again if it didn't hear back in time. Each event id is handled once."""

    def __init__(self, keep: int = 2000):
        self._ids: OrderedDict[str, None] = OrderedDict()
        self._keep = keep
        self._lock = threading.Lock()

    def first_time(self, event_id: str) -> bool:
        if not event_id:
            return True
        with self._lock:
            if event_id in self._ids:
                return False
            self._ids[event_id] = None
            while len(self._ids) > self._keep:
                self._ids.popitem(last=False)
            return True


def install_for_team(db: Session, team_id: str) -> SlackInstall | None:
    return db.scalar(select(SlackInstall).where(SlackInstall.team_id == team_id).execution_options(unscoped=True))


def member_for(state, db: Session, install: SlackInstall, slack_user: str) -> User | None:
    """The AgentDesk member with the same email as the Slack user, if they're in this workspace."""
    try:
        profile = client(state, install).call("users.info", params={"user": slack_user})["user"].get("profile", {})
    except SlackError as exc:
        if exc.token_dead:
            mark_broken(db, install, exc)
        return None
    email = str(profile.get("email") or "").strip().lower()
    if not email:
        return None
    return db.scalar(
        select(User).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(func.lower(User.email) == email, WorkspaceMember.workspace_id == install.workspace_id)
    )


def tell(state, db: Session, install: SlackInstall, channel: str, user: str, text: str, thread_ts: str | None = None) -> None:
    """A note only the person who wrote sees, so a channel isn't filled with setup messages."""
    body = {"channel": channel, "user": user, "text": text}
    if thread_ts:
        body["thread_ts"] = thread_ts
    try:
        client(state, install).call("chat.postEphemeral", json=body)
    except SlackError as exc:
        if exc.token_dead:
            mark_broken(db, install, exc)
        else:
            log.info("Slack note not shown: %s", exc.code)


# Plain messages that are people writing: no edits, deletions, joins or bot posts (AD-60).
PEOPLE_SUBTYPES = (None, "thread_broadcast", "file_share")


def handle(state, payload: dict) -> int | None:
    """Handle one event from Slack's Events API. Returns the chat message it made, if it made one."""
    event = payload.get("event") or {}
    kind = event.get("type")
    if kind not in ("app_mention", "message"):
        return None
    with state.db.SessionLocal() as db:
        install = install_for_team(db, str(payload.get("team_id") or ""))
        if install is None or install.status != "active":
            return None
        if kind == "app_mention":
            message_id = _mention(state, db, install, event)
        else:
            message_id = _thread_reply(state, db, install, event)
    if message_id is not None:
        from app.chat.service import dispatch

        state.streams.open(message_id)
        dispatch(state, message_id)  # answers it and posts the replies to the thread
    return message_id


def _thread_reply(state, db: Session, install: SlackInstall, event: dict) -> int | None:
    """AD-60: a reply in a thread AgentDesk is part of goes into the project's chat, mention or not.

    A reply that mentions @AgentDesk also arrives as an app_mention, which handles it; this skips it so it
    isn't added twice. Replies from people who aren't members stay in Slack, without a note each time.
    """
    if event.get("subtype") not in PEOPLE_SUBTYPES or event.get("bot_id") or not event.get("user"):
        return None
    if event.get("user") == install.bot_user_id or f"<@{install.bot_user_id}>" in str(event.get("text") or ""):
        return None
    ts, thread_ts = str(event.get("ts") or ""), event.get("thread_ts")
    if not thread_ts or thread_ts == ts:
        return None  # not a thread reply: the channel itself is only heard through mentions
    thread = db.scalar(select(SlackThread).where(
        SlackThread.install_id == install.id, SlackThread.channel_id == str(event.get("channel") or ""),
        SlackThread.thread_ts == str(thread_ts),
    ).execution_options(unscoped=True))
    if thread is None:
        return None
    user = member_for(state, db, install, str(event["user"]))
    if user is None:
        return None
    tenancy.bind(db, user.id, install.workspace_id)
    return _add(db, thread, user.id, from_slack(str(event.get("text") or ""), install.bot_user_id), ts)


def _add(db: Session, thread: SlackThread, user_id: int, content: str, ts: str) -> int | None:
    """The Slack message as the member's message in the thread's project, once."""
    if not content.strip():
        return None
    if db.scalar(select(Message.id).where(Message.slack_thread_id == thread.id, Message.slack_ts == ts)):
        return None  # already in the chat
    message = Message(
        project_id=thread.project_id, sender_type="user", content=content[:20000], user_id=user_id,
        slack_thread_id=thread.id, slack_ts=ts,
    )
    db.add(message)
    db.commit()
    return message.id


def _mention(state, db: Session, install: SlackInstall, event: dict) -> int | None:
    if event.get("bot_id") or event.get("user") == install.bot_user_id or not event.get("user"):
        return None  # AgentDesk's own posts, and other bots, never start work
    channel, ts, slack_user = str(event.get("channel") or ""), str(event.get("ts") or ""), str(event["user"])
    thread_ts = str(event.get("thread_ts") or ts)
    link = db.scalar(select(SlackChannel).where(
        SlackChannel.install_id == install.id, SlackChannel.channel_id == channel
    ).execution_options(unscoped=True))
    if link is None:
        tell(state, db, install, channel, slack_user, NOT_LINKED, event.get("thread_ts"))
        return None
    user = member_for(state, db, install, slack_user)
    if user is None:
        if install.status == "active":
            tell(state, db, install, channel, slack_user, NOT_A_MEMBER, event.get("thread_ts"))
        return None
    tenancy.bind(db, user.id, install.workspace_id)  # AD-36, AD-74: their workspace, logged as them
    content = from_slack(str(event.get("text") or ""), install.bot_user_id)
    if not parse_mentions(content):
        handles = db.scalars(select(Agent.handle).where(Agent.project_id == link.project_id).order_by(Agent.id)).all()
        names = ", ".join(f"@{h}" for h in handles) or "none yet"
        tell(state, db, install, channel, slack_user,
             f"Mention an agent after @AgentDesk, like @AgentDesk @{handles[0] if handles else 'ceo'} what's next? "
             f"Agents in this project: {names}.", event.get("thread_ts"))
        return None
    thread = db.scalar(select(SlackThread).where(
        SlackThread.install_id == install.id, SlackThread.channel_id == channel, SlackThread.thread_ts == thread_ts
    ))
    if thread is None:
        thread = SlackThread(install_id=install.id, project_id=link.project_id, channel_id=channel, thread_ts=thread_ts)
        db.add(thread)
        db.flush()
    return _add(db, thread, user.id, content, ts)
