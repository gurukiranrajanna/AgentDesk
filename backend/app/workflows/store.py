"""Finding a project's workflows by name, and keeping workflow and flow names apart (AD-117)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Flow, Workflow


def by_name(db: Session, project_id: int, name: str) -> Workflow | None:
    return db.scalar(select(Workflow).where(Workflow.project_id == project_id, Workflow.name == name))


def published(db: Session, project_id: int, name: str) -> Workflow | None:
    """The workflow chat runs as @flow:name, if one with that name has been published."""
    workflow = by_name(db, project_id, name)
    return workflow if workflow is not None and workflow.published_definition is not None else None


def name_in_use(db: Session, project_id: int, name: str, *, workflow_id: int | None = None) -> str | None:
    """Why the name can't be used for a workflow, or None. @flow:name has to mean one thing."""
    if db.scalar(select(Flow.id).where(Flow.project_id == project_id, Flow.name == name)) is not None:
        return f"This project already has an n8n flow called {name}, so @flow:{name} is taken."
    other = by_name(db, project_id, name)
    if other is not None and other.id != workflow_id:
        return f"This project already has a workflow called {name}."
    return None
