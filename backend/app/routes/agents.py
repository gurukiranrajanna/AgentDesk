"""Agent CRUD with a unique handle per project (AD-13), and each agent's own key and model (AD-159)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import providers
from app.auth import Membership, current_membership, require_owner
from app.config import Settings
from app.deps import get_app_settings, get_db
from app.errors import ApiError, conflict, not_found
from app.keys import key_for_agent, target_for_agent
from app.models import Agent, LlmKey, Project
from app.permissions import require
from app.routes.projects import get_project
from app.schemas import AgentCreate, AgentOut, AgentUpdate, RunsOn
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


def _model_needs_key() -> ApiError:
    message = "Pick one of your keys for this model, or leave the model empty to use the project's."
    return ApiError(422, "validation_error", message, [{"field": "body.model", "message": message, "type": "value_error"}])


def _check_key(db: Session, user_id: int, key_id: int | None, model: str | None) -> None:
    """AD-159: an agent can only use one of your own keys (as with a project, AD-38), and a model needs a key."""
    if key_id is not None:
        key = db.get(LlmKey, key_id)
        if key is None or key.user_id != user_id:
            raise not_found("Key", key_id)
    elif model:
        raise _model_needs_key()


def _out(db: Session, agent: Agent, settings: Settings, project: Project | None = None) -> AgentOut:
    """The agent with what it runs on now: its own key and model, or the project's (AD-159)."""
    out = AgentOut.model_validate(agent)
    key = key_for_agent(db, project or db.get(Project, agent.project_id), agent)
    if key is not None:
        target = target_for_agent(key, agent)
        provider = providers.get(key.provider)
        out.runs_on = RunsOn(
            provider=provider.id,
            provider_name=provider.name,
            model=providers.model_for(provider.id, target.model, settings.llm_model),
            paid=not provider.free,
            source="agent" if agent.llm_key_id == key.id else "project",
        )
    return out


def _handle_taken(db: Session, project_id: int, handle: str, except_id: int | None = None) -> bool:
    q = select(Agent.id).where(Agent.project_id == project_id, Agent.handle == handle)
    if except_id is not None:
        q = q.where(Agent.id != except_id)
    return db.scalar(q) is not None


@router.get("", response_model=list[AgentOut])
def list_agents(project_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)):
    project = get_project(db, project_id)
    agents = db.scalars(select(Agent).where(Agent.project_id == project_id).order_by(Agent.id)).all()
    return [_out(db, a, settings, project) for a in agents]


@router.post("", response_model=AgentOut, status_code=201, dependencies=[Depends(require("edit_agents"))])
def create_agent(
    project_id: int,
    body: AgentCreate,
    db: Session = Depends(get_db),
    m: Membership = Depends(current_membership),
    settings: Settings = Depends(get_app_settings),
):
    project = get_project(db, project_id)
    if _handle_taken(db, project_id, body.handle):
        raise _duplicate(body.handle)
    _check_key(db, m.user.id, body.llm_key_id, body.model)
    agent = Agent(project_id=project_id, **body.model_dump())
    db.add(agent)
    try:
        db.commit()
    except IntegrityError:  # a race with another request
        db.rollback()
        raise _duplicate(body.handle) from None
    return _out(db, agent, settings, project)


@router.post("/starter/{template}", response_model=list[AgentOut], status_code=201, dependencies=[Depends(require("edit_agents"))])
def add_starter_team(
    project_id: int, template: str, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
):
    """One click adds a starter team. Agents whose handle already exists are left as they are."""
    project = get_project(db, project_id)
    if template not in TEMPLATES:
        raise not_found("Template", template)
    created = []
    for spec in agents_for(template):
        if not _handle_taken(db, project_id, spec["handle"]):
            agent = Agent(project_id=project_id, **spec)
            db.add(agent)
            created.append(agent)
    db.commit()
    return [_out(db, a, settings, project) for a in created]


@router.get("/{agent_id}", response_model=AgentOut)
def read_agent(project_id: int, agent_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)):
    project = get_project(db, project_id)
    return _out(db, _get_agent(db, project_id, agent_id), settings, project)


@router.patch("/{agent_id}", response_model=AgentOut, dependencies=[Depends(require("edit_agents"))])
def update_agent(
    project_id: int,
    agent_id: int,
    body: AgentUpdate,
    db: Session = Depends(get_db),
    m: Membership = Depends(current_membership),
    settings: Settings = Depends(get_app_settings),
):
    project = get_project(db, project_id)
    agent = _get_agent(db, project_id, agent_id)
    sent = body.model_dump(exclude_unset=True)
    # AD-159: the key and model can be cleared with null; the other fields ignore null as before.
    changes = {k: v for k, v in sent.items() if v is not None and k not in ("llm_key_id", "model")}
    if "handle" in changes and _handle_taken(db, project_id, changes["handle"], except_id=agent.id):
        raise _duplicate(changes["handle"])
    if "llm_key_id" in sent or "model" in sent:
        key_id = sent["llm_key_id"] if "llm_key_id" in sent else agent.llm_key_id
        if "model" in sent:
            model = sent["model"]
        else:  # a new key starts on its own model; the old one may not exist there
            model = agent.model if key_id == agent.llm_key_id else None
        _check_key(db, m.user.id, key_id, model)
        changes["llm_key_id"], changes["model"] = key_id, model or None
    for field, value in changes.items():
        setattr(agent, field, value)
    db.commit()
    return _out(db, agent, settings, project)


@router.delete("/{agent_id}", status_code=204, dependencies=[Depends(require("edit_agents"))])
def delete_agent(project_id: int, agent_id: int, db: Session = Depends(get_db)):
    db.delete(_get_agent(db, project_id, agent_id))
    db.commit()
    return Response(status_code=204)
