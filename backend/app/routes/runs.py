"""Run log per message (AD-11)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.deps import get_db
from app.errors import not_found
from app.models import Message, Run
from app.routes.projects import get_project
from app.schemas import RunOut

router = APIRouter(prefix="/api/projects/{project_id}/runs", tags=["runs"], dependencies=[Depends(require_owner)])


@router.get("", response_model=list[RunOut])
def list_runs(
    project_id: int,
    message_id: Annotated[int | None, Query(ge=1, description="Only runs started by this message.")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    db: Session = Depends(get_db),
):
    get_project(db, project_id)
    q = select(Run).join(Message, Run.message_id == Message.id).where(Message.project_id == project_id)
    if message_id is not None:
        q = q.where(Run.message_id == message_id)
    return db.scalars(q.order_by(Run.id.desc()).limit(limit)).all()


@router.get("/{run_id}", response_model=RunOut)
def read_run(project_id: int, run_id: int, db: Session = Depends(get_db)):
    run = db.get(Run, run_id)
    if run is None or run.message.project_id != project_id:
        raise not_found("Run", run_id)
    return run
