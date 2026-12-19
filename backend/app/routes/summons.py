"""The cross-project summon log: one project's (AD-44) and the whole workspace's, with filters (AD-118)."""
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import owner_settings
from app.auth import require_owner
from app.chat.mentions import project_slug
from app.deps import get_db
from app.errors import ApiError, not_found
from app.models import Agent, Summon, User
from app.routes.projects import get_project
from app.schemas import SummonOut, SummonPage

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


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _utc_start_of(day: date, zone: ZoneInfo) -> datetime:
    """Midnight at the start of a day in the owner's time zone, as the naive UTC the database stores."""
    return datetime.combine(day, time(), tzinfo=zone).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


@router.get("/api/audit/summons", response_model=SummonPage)
def workspace_summons(
    request: Request,
    project_id: int | None = Query(default=None, description="Summons this project made or received"),
    agent_id: int | None = Query(default=None, description="Summons of this agent, or handoffs it made"),
    outcome: Literal["ran", "refused"] | None = None,
    from_: date | None = Query(default=None, alias="from", description="First day, in the owner's time zone"),
    to: date | None = Query(default=None, description="Last day, included, in the owner's time zone"),
    before_id: int | None = Query(default=None, ge=1, description="Only entries older than this one (paging)"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Every summon across projects in your workspace, newest first, narrowed by the filters given."""
    if from_ is not None and to is not None and from_ > to:
        raise ApiError(422, "validation_error", "The from date is after the to date.")
    q = select(Summon, User.email).outerjoin(User, User.id == Summon.by_user_id)
    if project_id is not None:
        get_project(db, project_id)
        q = q.where(or_(Summon.source_project_id == project_id, Summon.target_project_id == project_id))
    if agent_id is not None:
        agent = db.get(Agent, agent_id)
        if agent is None:
            raise not_found("Agent", agent_id)
        get_project(db, agent.project_id)  # another workspace's agent is "not found" too
        q = q.where(or_(Summon.agent_id == agent_id, Summon.by_agent_id == agent_id))
    if outcome is not None:
        q = q.where(Summon.outcome == outcome)
    tz = owner_settings.load(db, request.app.state.settings).timezone
    zone = _zone(tz)
    if from_ is not None:
        q = q.where(Summon.created_at >= _utc_start_of(from_, zone))
    if to is not None:
        q = q.where(Summon.created_at < _utc_start_of(to + timedelta(days=1), zone))
    if before_id is not None:
        q = q.where(Summon.id < before_id)
    rows = db.execute(q.order_by(Summon.id.desc()).limit(limit + 1)).all()
    items = [summon_out(row, email) for row, email in rows[:limit]]
    more = len(rows) > limit
    return SummonPage(items=items, next_before_id=items[-1].id if more else None, timezone=zone.key)

