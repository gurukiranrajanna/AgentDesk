"""Approve or reject from Slack (AD-59).

An approval card posted to a Slack thread has Approve and Reject buttons. A press comes here from Slack's
interactivity endpoint. The person who pressed is matched to an AgentDesk member by email (as for mentions,
AD-58), and the same rules apply as on the web: only roles allowed to approve can decide, a request is decided
once, and the decision is recorded with who made it and that it was made in Slack.
"""
import logging

from sqlalchemy import select

from app import approvals, decisions, tenancy
from app.models import Approval, WorkspaceMember
from app.permissions import can
from app.slack.events import NOT_A_MEMBER, install_for_team, member_for, tell
from app.slack.sync import APPROVE, REJECT, refresh_card

log = logging.getLogger(__name__)

NOT_ALLOWED = "Only an owner or admin can approve or reject requests. Ask one of them to decide this one."
GONE = "This request isn't in AgentDesk any more."


def _now(fn, *args) -> None:
    """Slack's handler already runs after Slack has its answer, so follow-ups run straight away."""
    fn(*args)


def handle(state, payload: dict) -> str | None:
    """Handle one button press. Returns the decision it made, if it made one."""
    if payload.get("type") != "block_actions":
        return None
    action = next((a for a in payload.get("actions") or [] if a.get("action_id") in (APPROVE, REJECT)), None)
    if action is None:
        return None
    try:
        approval_id = int(action.get("value") or "")
    except ValueError:
        return None
    status = "approved" if action["action_id"] == APPROVE else "rejected"
    slack_user = str((payload.get("user") or {}).get("id") or "")
    channel = str((payload.get("channel") or {}).get("id") or "")
    thread_ts = (payload.get("message") or {}).get("thread_ts")
    with state.db.SessionLocal() as db:
        install = install_for_team(db, str((payload.get("team") or {}).get("id") or ""))
        if install is None or install.status != "active" or not slack_user:
            return None

        def say(text: str) -> None:
            tell(state, db, install, channel, slack_user, text, thread_ts)

        user = member_for(state, db, install, slack_user)
        if user is None:
            say(NOT_A_MEMBER)
            return None
        role = db.scalar(select(WorkspaceMember.role).where(
            WorkspaceMember.workspace_id == install.workspace_id, WorkspaceMember.user_id == user.id
        ))
        if role is None or not can(role, "approve"):
            say(NOT_ALLOWED)
            return None
        tenancy.bind(db, user.id, install.workspace_id)  # another workspace's approval reads as not there
        approval = db.get(Approval, approval_id)
        if approval is None:
            say(GONE)
            return None
        try:
            decisions.decide(db, approval, status, user_id=user.id, via="slack")
        except approvals.AlreadyDecided:
            db.refresh(approval)
            refresh_card(state, approval.id)
            say(f"This request was already {approval.status}, so it can't be changed.")
            return None
        decisions.follow_up(state, db, approval, _now)
        return status
