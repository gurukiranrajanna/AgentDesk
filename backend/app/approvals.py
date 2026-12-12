"""Approval decisions (AD-71, AD-92). A pending request is decided once and only once."""
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Approval, utcnow


class AlreadyDecided(Exception):
    pass


def decide(db: Session, approval: Approval, status: str) -> Approval:
    """Approve or reject a pending request. The update only matches while it is still pending,
    so two decisions racing each other can't both win. The caller commits."""
    if status not in ("approved", "rejected"):
        raise ValueError(status)
    result = db.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status == "pending")
        .values(status=status, decided_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise AlreadyDecided(f"Approval {approval.id} was already decided.")
    db.refresh(approval)
    return approval
