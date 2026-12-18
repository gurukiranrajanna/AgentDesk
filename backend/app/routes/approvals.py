"""Approval requests: list them and let the owner approve or reject (AD-92)."""
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app import approvals
from app.auth import require_owner
from app.chat.service import ChatService, dispatch, resume_flow
from app.deps import get_db
from app.errors import conflict, not_found
from app.models import Agent, Approval, Artifact, Message, Run
from app.permissions import require
from app.routes.projects import get_project
from app.schemas import ApprovalDecision, ApprovalOut
from app.workflows.steps import resume_after_approval, waiting_step

router = APIRouter(tags=["approvals"], dependencies=[Depends(require_owner)])

Status = Literal["pending", "approved", "rejected"]


def _listing(q, status: Status | None, limit: int):
    if status is not None:
        q = q.where(Approval.status == status)
    pending_first = case((Approval.status == "pending", 0), else_=1)
    return q.order_by(pending_first, Approval.created_at.desc(), Approval.id.desc()).limit(limit)


@router.get("/api/approvals", response_model=list[ApprovalOut])
def list_all(
    status: Annotated[Status | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    db: Session = Depends(get_db),
):
    """Pending and recent approvals across projects, pending first."""
    return db.scalars(_listing(select(Approval), status, limit)).all()


@router.get("/api/projects/{project_id}/approvals", response_model=list[ApprovalOut])
def list_for_project(
    project_id: int,
    status: Annotated[Status | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    db: Session = Depends(get_db),
):
    get_project(db, project_id)
    return db.scalars(_listing(select(Approval).where(Approval.project_id == project_id), status, limit)).all()


def _decide(db: Session, approval_id: int, status: str) -> Approval:
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise not_found("Approval", approval_id)
    try:
        approvals.decide(db, approval, status)
    except approvals.AlreadyDecided:
        raise conflict(f"This request was already {approval.status}, so it can't be changed.") from None
    db.commit()
    return approval


def _tell_agent(db: Session, approval: Approval) -> Message | None:
    """AD-27: the owner's decision goes into the chat as the owner's message.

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
    message = Message(
        project_id=approval.project_id, sender_type="user", content=content,
        task_id=run.task_id if run else None, approval_id=approval.id,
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


def _respond(db: Session, approval: Approval, request: Request, background: BackgroundTasks) -> ApprovalDecision:
    _apply_to_artifact(db, approval)
    step = waiting_step(db, approval)
    if step is not None:
        # AD-49: a workflow paused at an approval step carries on, or stops, once the owner decides.
        background.add_task(resume_after_approval, request.app.state, step.id, approval.status == "approved")
        return ApprovalDecision.model_validate(
            {**ApprovalOut.model_validate(approval).model_dump(), "follow_up_message_id": None}
        )
    flow_run = _flow_run(db, approval)
    if flow_run is not None:
        # AD-76: a paused flow runs only after approval; a rejection closes it without calling the webhook.
        state = request.app.state
        if approval.status == "approved":
            background.add_task(resume_flow, state, flow_run.id)
        else:
            ChatService(db, state.runner_factory, state.cipher, defaults=state.settings).reject_flow(flow_run.id)
        return ApprovalDecision.model_validate(
            {**ApprovalOut.model_validate(approval).model_dump(), "follow_up_message_id": None}
        )
    follow_up = _tell_agent(db, approval)
    if follow_up is not None and approval.status == "approved":
        request.app.state.streams.open(follow_up.id)
        background.add_task(dispatch, request.app.state, follow_up.id)
    return ApprovalDecision.model_validate(
        {**ApprovalOut.model_validate(approval).model_dump(),
         "follow_up_message_id": follow_up.id if follow_up else None}
    )


@router.post("/api/approvals/{approval_id}/approve", response_model=ApprovalDecision, dependencies=[Depends(require("approve"))])
def approve(approval_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    return _respond(db, _decide(db, approval_id, "approved"), request, background)


@router.post("/api/approvals/{approval_id}/reject", response_model=ApprovalDecision, dependencies=[Depends(require("approve"))])
def reject(approval_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    return _respond(db, _decide(db, approval_id, "rejected"), request, background)
