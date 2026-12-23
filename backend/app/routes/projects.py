"""Project CRUD (AD-12)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import permissions, tenancy
from app.auth import Membership, current_membership, require_owner
from app.deps import get_db
from app.errors import not_found
from app.models import Agent, LlmKey, Project
from app.permissions import require
from app.schemas import ProjectCreate, ProjectOut, ProjectUpdate

router = APIRouter(prefix="/api/projects", tags=["projects"], dependencies=[Depends(require_owner)])


def get_project(db: Session, project_id: int) -> Project:
    """The project, if it is in the request's workspace (AD-36). Another workspace's project is "not found"."""
    project = db.get(Project, project_id)
    ws = tenancy.workspace_id(db)
    if project is None or (ws is not None and project.workspace_id != ws):
        raise not_found("Project", project_id)
    return project


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    q = select(Project).where(Project.workspace_id == tenancy.workspace_id(db))
    return db.scalars(q.order_by(Project.created_at, Project.id)).all()


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(name=body.name, description=body.description, workspace_id=tenancy.workspace_id(db))
    db.add(project)
    db.commit()
    return project


@router.get("/{project_id}", response_model=ProjectOut)
def read_project(project_id: int, db: Session = Depends(get_db)):
    return get_project(db, project_id)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int, body: ProjectUpdate, db: Session = Depends(get_db), m: Membership = Depends(current_membership)
):
    user = m.user
    project = get_project(db, project_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("summons") is not None:
        permissions.check(m, "manage_workspace")  # AD-42: it decides who outside the project reaches its agents
    if "evaluator_agent_id" in changes:
        permissions.check(m, "edit_agents")  # AD-160: it adds a model call to every agent reply here
        agent_id = changes.pop("evaluator_agent_id")
        agent = db.get(Agent, agent_id) if agent_id is not None else None
        if agent_id is not None and (agent is None or agent.project_id != project.id):
            raise not_found("Agent", agent_id)  # the reviewer must be one of this project's own agents
        project.evaluator_agent_id = agent_id
    if "llm_key_id" in changes:
        key_id = changes.pop("llm_key_id")
        key = db.get(LlmKey, key_id) if key_id is not None else None
        # AD-38: you can only point a project at one of your own keys.
        if key_id is not None and (key is None or key.user_id != user.id):
            raise not_found("Key", key_id)
        project.llm_key_id = key_id
    for field, value in changes.items():
        if value is not None:
            setattr(project, field, value)
    db.commit()
    return project


@router.delete("/{project_id}", status_code=204, dependencies=[Depends(require("delete_projects"))])
def delete_project(project_id: int, db: Session = Depends(get_db)):
    db.delete(get_project(db, project_id))
    db.commit()
    return Response(status_code=204)
