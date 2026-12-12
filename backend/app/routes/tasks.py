"""Tasks: create a task and change its status, owner or text (AD-26); list and read them (AD-119)."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.deps import get_db
from app.errors import ApiError, not_found
from app.models import Agent, Artifact, Run, Task
from app.routes.projects import get_project
from app.schemas import TaskCreate, TaskDetail, TaskOut, TaskStatus, TaskUpdate

router = APIRouter(prefix="/api/projects/{project_id}/tasks", tags=["tasks"], dependencies=[Depends(require_owner)])


def get_task(db: Session, project_id: int, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.project_id != project_id:
        raise not_found("Task", task_id)
    return task


def _check_owner(db: Session, project_id: int, agent_id: int | None) -> None:
    if agent_id is None:
        return
    agent = db.get(Agent, agent_id)
    if agent is None or agent.project_id != project_id:
        raise ApiError(
            422, "validation_error", "The task owner must be an agent in this project.",
            [{"field": "owner_agent_id", "message": f"Agent {agent_id} is not in this project."}],
        )


@router.get("", response_model=list[TaskOut])
def list_tasks(
    project_id: int,
    status: Annotated[TaskStatus | None, Query(description="Only tasks with this status.")] = None,
    owner_agent_id: Annotated[int | None, Query(ge=1)] = None,
    db: Session = Depends(get_db),
):
    """A project's tasks in board order: by status column, then oldest first."""
    get_project(db, project_id)
    q = select(Task).where(Task.project_id == project_id)
    if status is not None:
        q = q.where(Task.status == status)
    if owner_agent_id is not None:
        q = q.where(Task.owner_agent_id == owner_agent_id)
    tasks = db.scalars(q.order_by(Task.id)).all()
    order = {s: i for i, s in enumerate(("todo", "in_progress", "in_review", "done"))}
    return sorted(tasks, key=lambda t: order[t.status])


@router.get("/{task_id}", response_model=TaskDetail)
def read_task(project_id: int, task_id: int, db: Session = Depends(get_db)):
    task = get_task(db, project_id, task_id)
    runs = db.scalars(select(Run).where(Run.task_id == task.id).order_by(Run.id.desc()).limit(100)).all()
    artifacts = db.scalars(select(Artifact).where(Artifact.task_id == task.id).order_by(Artifact.id)).all()
    return TaskDetail.model_validate(
        {**TaskOut.model_validate(task).model_dump(), "runs": runs, "artifacts": artifacts}
    )


@router.post("", response_model=TaskOut, status_code=201)
def create_task(project_id: int, body: TaskCreate, db: Session = Depends(get_db)):
    get_project(db, project_id)
    _check_owner(db, project_id, body.owner_agent_id)
    task = Task(project_id=project_id, **body.model_dump())
    db.add(task)
    db.commit()
    return task


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(project_id: int, task_id: int, body: TaskUpdate, db: Session = Depends(get_db)):
    task = get_task(db, project_id, task_id)
    changes = body.model_dump(exclude_unset=True)
    for field in ("title", "status"):
        if field in changes and changes[field] is None:
            del changes[field]  # these can't be cleared
    if "owner_agent_id" in changes:
        _check_owner(db, project_id, changes["owner_agent_id"])
    for field, value in changes.items():
        setattr(task, field, "" if field == "description" and value is None else value)
    db.commit()
    return task
