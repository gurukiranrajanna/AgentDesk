"""Workflow run history and retries (AD-50)."""
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.deps import get_db
from app.errors import conflict, not_found
from app.models import WorkflowRun, WorkflowStepRun
from app.routes.projects import get_project
from app.schemas import WorkflowRunDetail, WorkflowRunOut, WorkflowRunPage
from app.workflows.engine import Engine, NotRetryable
from app.workflows.steps import retry_run

router = APIRouter(tags=["workflows"], dependencies=[Depends(require_owner)])


def get_run(db: Session, run_id: int) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None:
        raise not_found("Workflow run", run_id)
    get_project(db, run.project_id)  # another workspace's run is "not found" too
    return run


@router.get("/api/projects/{project_id}/workflow-runs", response_model=WorkflowRunPage)
def list_runs(
    project_id: int,
    workflow_id: int | None = None,
    status: Literal["running", "waiting", "done", "failed"] | None = None,
    before_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """The project's workflow runs, newest first. Pass next_before_id back as before_id for older ones."""
    get_project(db, project_id)
    q = select(WorkflowRun).where(WorkflowRun.project_id == project_id)
    if workflow_id is not None:
        q = q.where(WorkflowRun.workflow_id == workflow_id)
    if status is not None:
        q = q.where(WorkflowRun.status == status)
    if before_id is not None:
        q = q.where(WorkflowRun.id < before_id)
    rows = db.scalars(q.order_by(WorkflowRun.id.desc()).limit(limit + 1)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return WorkflowRunPage(
        items=[WorkflowRunOut.model_validate(r) for r in rows], next_before_id=rows[-1].id if more else None
    )


@router.get("/api/workflow-runs/{workflow_run_id}", response_model=WorkflowRunDetail)
def run_detail(workflow_run_id: int, db: Session = Depends(get_db)):
    """One run with every step attempt, oldest first."""
    run = get_run(db, workflow_run_id)
    steps = db.scalars(
        select(WorkflowStepRun).where(WorkflowStepRun.run_id == run.id).order_by(WorkflowStepRun.id)
    ).all()
    return WorkflowRunDetail.model_validate({**WorkflowRunOut.model_validate(run).model_dump(), "steps": steps})


@router.post("/api/workflow-runs/{workflow_run_id}/retry", response_model=WorkflowRunOut, status_code=202)
def retry(workflow_run_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Try a failed run again from the step that failed; the steps before it keep their outputs."""
    run = get_run(db, workflow_run_id)
    try:
        Engine(db).claim_retry(run)
    except NotRetryable as exc:
        raise conflict(str(exc)) from None
    background.add_task(retry_run, request.app.state, run.id)
    return WorkflowRunOut.model_validate(run)
