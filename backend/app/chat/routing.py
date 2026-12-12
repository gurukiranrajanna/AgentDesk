"""Route parsed mentions to agents or flows (AD-8). Unknown targets are kept so they get a reply (AD-10)."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chat.mentions import Mention, parse_mentions, project_slug
from app.models import Agent, Project


@dataclass(frozen=True)
class AgentTarget:
    mention: Mention
    agent: Agent


@dataclass(frozen=True)
class FlowTarget:
    mention: Mention
    name: str


@dataclass(frozen=True)
class UnknownTarget:
    mention: Mention
    reason: str


Target = AgentTarget | FlowTarget | UnknownTarget


def route(db: Session, project: Project, content: str) -> list[Target]:
    return [_resolve(db, project, m) for m in parse_mentions(content)]


def _resolve(db: Session, project: Project, mention: Mention) -> Target:
    if mention.kind == "flow":
        # Flows are checked against the registry when they run (AD-120); unknown names are reported there.
        return FlowTarget(mention, mention.name)
    if mention.kind == "agent":
        agent = _agent(db, project.id, mention.name)
        if agent is None:
            return UnknownTarget(mention, f"No agent in this project is called {mention.text}.")
        return AgentTarget(mention, agent)
    target_project = _project_by_slug(db, mention.project)
    if target_project is None:
        return UnknownTarget(mention, f"No project is called {mention.project}.")
    agent = _agent(db, target_project.id, mention.name)
    if agent is None:
        return UnknownTarget(mention, f"No agent in {target_project.name} is called @{mention.name}.")
    return AgentTarget(mention, agent)


def _agent(db: Session, project_id: int, handle: str) -> Agent | None:
    return db.scalar(select(Agent).where(Agent.project_id == project_id, Agent.handle == handle))


def _project_by_slug(db: Session, slug: str | None) -> Project | None:
    for p in db.scalars(select(Project).order_by(Project.id)):
        if project_slug(p.name) == slug:
            return p
    return None
