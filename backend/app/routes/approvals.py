"""Approval requests: list them and let the owner approve or reject (AD-92)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app import approvals
from app.auth import require_owner
from app.deps import get_db
from app.errors import conflict, not_found
from app.models import Approval
from app.routes.projects import get_project
from app.schemas import ApprovalOut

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


@router.post("/api/approvals/{approval_id}/approve", response_model=ApprovalOut)
def approve(approval_id: int, db: Session = Depends(get_db)):
    return _decide(db, approval_id, "approved")


@router.post("/api/approvals/{approval_id}/reject", response_model=ApprovalOut)
def reject(approval_id: int, db: Session = Depends(get_db)):
    return _decide(db, approval_id, "rejected")
