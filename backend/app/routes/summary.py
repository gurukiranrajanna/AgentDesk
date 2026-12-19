"""Project summary for the header (AD-115): agents, open tasks, approvals waiting, model and key status."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import providers
from app.auth import require_owner
from app.config import Settings
from app.deps import get_app_settings, get_db
from app.keys import key_for_project
from app.models import Agent, Approval, Task
from app.routes.projects import get_project
from app.schemas import KeyStatus, ProjectSummary

router = APIRouter(prefix="/api/projects/{project_id}", tags=["projects"], dependencies=[Depends(require_owner)])


def _count(db: Session, q) -> int:
    return db.scalar(select(func.count()).select_from(q.subquery())) or 0


@router.get("/summary", response_model=ProjectSummary)
def project_summary(project_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)):
    project = get_project(db, project_id)
    key = key_for_project(db, project)
    if key is None:
        key_status = KeyStatus(status="missing")
        model = settings.llm_model
    else:
        key_status = KeyStatus(
            status="set",
            last4=key.last4,
            source="project" if project.llm_key_id is not None else "default",
            provider=key.provider,
        )
        model = providers.model_for(key.provider, key.model, settings.llm_model)  # AD-158: the key picks the model
    return ProjectSummary(
        project_id=project.id,
        agents=_count(db, select(Agent.id).where(Agent.project_id == project.id)),
        open_tasks=_count(db, select(Task.id).where(Task.project_id == project.id, Task.status != "done")),
        approvals_waiting=_count(
            db, select(Approval.id).where(Approval.project_id == project.id, Approval.status == "pending")
        ),
        model=model if settings.runner == "claude" else "stub",
        key=key_status,
    )
