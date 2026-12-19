"""Approval decisions (AD-71, AD-92). A pending request is decided once and only once."""
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Approval, utcnow


class AlreadyDecided(Exception):
    pass


VIA = ("web", "slack")


def decide(db: Session, approval: Approval, status: str, *, user_id: int | None = None, via: str | None = None) -> Approval:
    """Approve or reject a pending request. The update only matches while it is still pending,
    so two decisions racing each other can't both win. Who decided, and where, is kept (AD-59). The caller commits."""
    if status not in ("approved", "rejected") or (via is not None and via not in VIA):
        raise ValueError(status)
    result = db.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status == "pending")
        .values(status=status, decided_at=utcnow(), decided_by_user_id=user_id, decided_via=via)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        raise AlreadyDecided(f"Approval {approval.id} was already decided.")
    db.refresh(approval)
    return approval


APPROVAL_LINE_PREFIX = "approval needed:"
MAX_DESCRIPTION = 2000


def approval_requests(text: str) -> list[str]:
    """Lines in an agent reply that ask the owner to sign something off, outside code blocks."""
    found: list[str] = []
    in_code = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if not in_code and stripped.lower().startswith(APPROVAL_LINE_PREFIX):
            what = stripped[len(APPROVAL_LINE_PREFIX):].strip()[:MAX_DESCRIPTION]
            if what and what not in found:
                found.append(what)
    return found


def request(db: Session, project_id: int, description: str, *, agent_id: int | None = None,
            run_id: int | None = None, artifact_id: int | None = None) -> Approval:
    """Open a pending approval. The caller commits."""
    approval = Approval(
        project_id=project_id, description=description[:MAX_DESCRIPTION], requested_by_agent_id=agent_id,
        run_id=run_id, artifact_id=artifact_id,
    )
    db.add(approval)
    db.flush()
    return approval


HOW_TO_ASK = (
    "Before anything that spends money, reaches people outside the team, deletes work or can't be undone, "
    "ask the owner first: write a line starting with \"Approval needed:\" that says exactly what you want "
    "to do, then stop and wait. Don't do it until the owner approves."
)
