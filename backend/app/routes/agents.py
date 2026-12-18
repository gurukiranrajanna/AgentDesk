"""Agent CRUD with a unique handle per project (AD-13)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import require_owner
from app.deps import get_db
from app.errors import conflict, not_found
from app.models import Agent
from app.permissions import require
from app.routes.projects import get_project
from app.schemas import AgentCreate, AgentOut, AgentUpdate
from app.templates import TEMPLATES, agents_for

router = APIRouter(prefix="/api/projects/{project_id}/agents", tags=["agents"], dependencies=[Depends(require_owner)])


def _duplicate(handle: str):
    return conflict(
        f"Another agent in this project already uses @{handle}.",
        [{"field": "handle", "message": "This handle is already taken in this project."}],
    )


def _get_agent(db: Session, project_id: int, agent_id: int) -> Agent:
    agent = db.get(Agent, agent_id)
    if agent is None or agent.project_id != project_id:
        raise not_found("Agent", agent_id)
    return agent


def _handle_taken(db: Session, project_id: int, handle: str, except_id: int | None = None) -> bool:
    q = select(Agent.id).where(Agent.project_id == project_id, Agent.handle == handle)
    if except_id is not None:
        q = q.where(Agent.id != except_id)
    return db.scalar(q) is not None


@router.get("", response_model=list[AgentOut])
def list_agents(project_id: int, db: Session = Depends(get_db)):
    get_project(db, project_id)
    return db.scalars(select(Agent).where(Agent.project_id == project_id).order_by(Agent.id)).all()


@router.post("", response_model=AgentOut, status_code=201, dependencies=[Depends(require("edit_agents"))])
def create_agent(project_id: int, body: AgentCreate, db: Session = Depends(get_db)):
    get_project(db, project_id)
    if _handle_taken(db, project_id, body.handle):
        raise _duplicate(body.handle)
    agent = Agent(project_id=project_id, **body.model_dump())
    db.add(agent)
    try:
        db.commit()
    except IntegrityError:  # a race with another request
        db.rollback()
        raise _duplicate(body.handle) from None
    return agent


@router.post("/starter/{template}", response_model=list[AgentOut], status_code=201, dependencies=[Depends(require("edit_agents"))])
def add_starter_team(project_id: int, template: str, db: Session = Depends(get_db)):
    """One click adds a starter team. Agents whose handle already exists are left as they are."""
    get_project(db, project_id)
    if template not in TEMPLATES:
        raise not_found("Template", template)
    created = []
    for spec in agents_for(template):
        if not _handle_taken(db, project_id, spec["handle"]):
            agent = Agent(project_id=project_id, **spec)
            db.add(agent)
            created.append(agent)
    db.commit()
    return created


@router.get("/{agent_id}", response_model=AgentOut)
def read_agent(project_id: int, agent_id: int, db: Session = Depends(get_db)):
    return _get_agent(db, project_id, agent_id)


@router.patch("/{agent_id}", response_model=AgentOut, dependencies=[Depends(require("edit_agents"))])
def update_agent(project_id: int, agent_id: int, body: AgentUpdate, db: Session = Depends(get_db)):
    agent = _get_agent(db, project_id, agent_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "handle" in changes and _handle_taken(db, project_id, changes["handle"], except_id=agent.id):
        raise _duplicate(changes["handle"])
    for field, value in changes.items():
        setattr(agent, field, value)
    db.commit()
    return agent


@router.delete("/{agent_id}", status_code=204, dependencies=[Depends(require("edit_agents"))])
def delete_agent(project_id: int, agent_id: int, db: Session = Depends(get_db)):
    db.delete(_get_agent(db, project_id, agent_id))
    db.commit()
    return Response(status_code=204)
