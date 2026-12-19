"""Route parsed mentions to agents or flows (AD-8). Unknown targets are kept so they get a reply (AD-10).

@project/agent resolves across every project in the workspace (AD-41). The session is bound to one workspace
(app/tenancy.py), so another workspace's projects are never candidates.
"""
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
    """One target per mention, except that two mentions of the same agent (@cto and @shop/cto) run it once."""
    targets: list[Target] = []
    seen: set[int] = set()
    for mention in parse_mentions(content):
        target = _resolve(db, project, mention)
        if isinstance(target, AgentTarget):
            if target.agent.id in seen:
                continue
            seen.add(target.agent.id)
        targets.append(target)
    return targets


def _resolve(db: Session, project: Project, mention: Mention) -> Target:
    if mention.kind == "flow":
        # Flows are checked against the registry when they run (AD-120); unknown names are reported there.
        return FlowTarget(mention, mention.name)
    if mention.kind == "agent":
        agent = _agent(db, project.id, mention.name)
        if agent is None:
            return UnknownTarget(mention, f"No agent in this project is called {mention.text}.")
        return AgentTarget(mention, agent)
    matches = projects_by_slug(db, mention.project)
    if not matches:
        return UnknownTarget(mention, f"No project in this workspace is called {mention.project}.")
    if len(matches) > 1 and project not in matches:
        names = " and ".join(f'"{p.name}"' for p in matches)
        return UnknownTarget(
            mention, f"{mention.text} could mean {names}. Rename one of those projects so the name is clear."
        )
    # Your own project wins a tie: @website/cto from inside Website is its own CTO.
    target_project = project if project in matches else matches[0]
    agent = _agent(db, target_project.id, mention.name)
    if agent is None:
        return UnknownTarget(mention, f"No agent in {target_project.name} is called @{mention.name}.")
    return AgentTarget(mention, agent)


def _agent(db: Session, project_id: int, handle: str) -> Agent | None:
    return db.scalar(select(Agent).where(Agent.project_id == project_id, Agent.handle == handle))


def projects_by_slug(db: Session, slug: str | None) -> list[Project]:
    """The workspace's projects whose name makes this slug. Two projects can share one ("Shop" and "shop!")."""
    return [p for p in db.scalars(select(Project).order_by(Project.id)) if project_slug(p.name) == slug]
