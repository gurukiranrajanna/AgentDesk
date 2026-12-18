"""The cross-project summon log for one project (AD-44)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.chat.mentions import project_slug
from app.deps import get_db
from app.models import Summon, User
from app.routes.projects import get_project
from app.schemas import SummonOut

router = APIRouter(tags=["summons"], dependencies=[Depends(require_owner)])


def summon_out(row: Summon, email: str | None) -> SummonOut:
    return SummonOut(
        id=row.id, created_at=row.created_at, outcome=row.outcome, reason=row.reason,
        source_project_id=row.source_project_id, source_project_name=row.source_project_name,
        target_project_id=row.target_project_id, target_project_name=row.target_project_name,
        agent_id=row.agent_id, agent_mention=f"@{project_slug(row.target_project_name)}/{row.agent_handle}",
        by_user=email, by_agent=row.by_agent_mention, message_id=row.message_id, run_id=row.run_id,
    )


@router.get("/api/projects/{project_id}/summons", response_model=list[SummonOut])
def project_summons(
    project_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Summons this project made or received, newest first."""
    get_project(db, project_id)
    rows = db.execute(
        select(Summon, User.email)
        .outerjoin(User, User.id == Summon.by_user_id)
        .where(or_(Summon.source_project_id == project_id, Summon.target_project_id == project_id))
        .order_by(Summon.created_at.desc(), Summon.id.desc())
        .limit(limit)
    ).all()
    return [summon_out(row, email) for row, email in rows]
