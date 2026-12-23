"""Approval decisions (AD-71, AD-92). A pending request is decided once and only once."""
import re
from dataclasses import dataclass

from sqlalchemy import update
from sqlalchemy.orm import Session

from app import actions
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
# AD-161: "Approval needed:" or "Approval needed (read_file):", the kind of step in brackets.
APPROVAL_LINE = re.compile(r"^approval needed\s*(?:[(\[]\s*([A-Za-z0-9_ -]{0,40})\s*[)\]])?\s*:", re.IGNORECASE)


@dataclass(frozen=True)
class Ask:
    kind: str  # what the agent called the step; empty when it didn't say
    what: str


def asks(text: str) -> list[Ask]:
    """Lines in an agent reply that ask the owner to sign something off, outside code blocks."""
    found: list[Ask] = []
    in_code = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not (m := APPROVAL_LINE.match(stripped)):
            continue
        what = stripped[m.end():].strip()[:MAX_DESCRIPTION]
        kind = (m.group(1) or "").strip().lower().replace(" ", "_")
        if what and all(a.what != what for a in found):
            found.append(Ask(kind, what))
    return found


def approval_requests(text: str) -> list[str]:
    """What each "Approval needed" line in an agent reply asks for (AD-92)."""
    return [a.what for a in asks(text)]


def request(db: Session, project_id: int, description: str, *, agent_id: int | None = None,
            run_id: int | None = None, artifact_id: int | None = None, kind: str | None = None) -> Approval:
    """Open a pending approval, recording what kind of step it is and why it asks (AD-161). The caller commits."""
    decision = actions.classify(kind)
    approval = Approval(
        project_id=project_id, description=description[:MAX_DESCRIPTION], requested_by_agent_id=agent_id,
        run_id=run_id, artifact_id=artifact_id, action_type=decision.kind,
        reason=decision.reason if decision.needs_approval else "It only reads, but it was sent for approval anyway.",
    )
    db.add(approval)
    db.flush()
    return approval


HOW_TO_ASK = (
    "Before anything that spends money, reaches people outside the team, deletes work or can't be undone, "
    "ask the owner first: write a line starting with \"Approval needed:\" that says exactly what you want "
    "to do, then stop and wait. Don't do it until the owner approves. A step that only reads ("
    + ", ".join(actions.SAFE) + ") doesn't need the owner: write \"Approval needed (read_file):\" with its kind "
    "and carry on. Every other kind still waits for the owner."
)
