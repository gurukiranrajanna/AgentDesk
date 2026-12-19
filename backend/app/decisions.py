"""What happens once an approval is decided, wherever it was decided: the web or Slack (AD-27, AD-49, AD-76, AD-59).

`run_later(fn, *args)` runs slow follow-ups after the caller has answered: a web route passes its
BackgroundTasks.add_task, and Slack's background handler runs them straight away.
"""
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import approvals
from app.chat.service import ChatService, dispatch, resume_flow
from app.models import Agent, Approval, Artifact, Message, Run
from app.slack import sync as slack_sync
from app.workflows.steps import resume_after_approval, waiting_step

RunLater = Callable[..., None]


def decide(db: Session, approval: Approval, status: str, *, user_id: int | None, via: str) -> Approval:
    """Raises approvals.AlreadyDecided if someone else got there first."""
    approvals.decide(db, approval, status, user_id=user_id, via=via)
    db.commit()
    return approval


def _card(db: Session, approval: Approval) -> Message | None:
    """The chat message that asked for the approval, if there is one."""
    return db.scalar(
        select(Message).where(Message.approval_id == approval.id, Message.sender_type == "system").order_by(Message.id)
    )


def _tell_agent(db: Session, approval: Approval, user_id: int | None) -> Message | None:
    """AD-27: the decision goes into the chat as the decider's message.

    An approval mentions the agent that asked, so it carries on; nothing it asked for ran before this.
    A rejection mentions nobody, so no agent runs, but the agents see it in the chat history.
    """
    agent = db.get(Agent, approval.requested_by_agent_id) if approval.requested_by_agent_id else None
    if agent is None:
        return None
    run = db.get(Run, approval.run_id) if approval.run_id else None
    if approval.status == "approved":
        content = f"@{agent.handle} Approved: {approval.description}. Go ahead."
    else:
        content = f"Rejected {agent.name}'s request: {approval.description}. Don't go ahead with it."
    card = _card(db, approval)
    message = Message(
        project_id=approval.project_id, sender_type="user", content=content, user_id=user_id,
        task_id=run.task_id if run else None, approval_id=approval.id,
        # AD-59: a request asked in a Slack thread is answered in that thread.
        slack_thread_id=card.slack_thread_id if card is not None else None,
    )
    db.add(message)
    db.commit()
    return message


def _apply_to_artifact(db: Session, approval: Approval) -> None:
    """AD-23: an approved artifact request makes the artifact approved, if it is still under review."""
    if approval.artifact_id is None or approval.status != "approved":
        return
    artifact = db.get(Artifact, approval.artifact_id)
    if artifact is not None and artifact.state == "reviewed":
        artifact.state = "approved"
        db.commit()


def _flow_run(db: Session, approval: Approval) -> Run | None:
    run = db.get(Run, approval.run_id) if approval.run_id else None
    return run if run is not None and run.kind == "flow" else None


def follow_up(state, db: Session, approval: Approval, run_later: RunLater) -> Message | None:
    """Carry out a decision. Returns the chat message that tells the agent, if one was written."""
    _apply_to_artifact(db, approval)
    run_later(slack_sync.refresh_card, state, approval.id)  # AD-59: the Slack card shows the decision
    step = waiting_step(db, approval)
    if step is not None:
        # AD-49: a workflow paused at an approval step carries on, or stops, once someone decides.
        run_later(resume_after_approval, state, step.id, approval.status == "approved")
        return None
    flow_run = _flow_run(db, approval)
    if flow_run is not None:
        # AD-76: a paused flow runs only after approval; a rejection closes it without calling the webhook.
        if approval.status == "approved":
            run_later(resume_flow, state, flow_run.id)
        else:
            ChatService(db, state.runner_factory, state.cipher, defaults=state.settings).reject_flow(flow_run.id)
        return None
    message = _tell_agent(db, approval, approval.decided_by_user_id)
    if message is None:
        return None
    if approval.status == "approved":
        state.streams.open(message.id)
        run_later(dispatch, state, message.id)  # posts the agent's answer to the Slack thread too
    return message
