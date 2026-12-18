"""Summoning an agent from another project, and who may (AD-42).

A project decides who may summon its agents from elsewhere in the workspace: anyone, only owners and
admins, or nobody. The check uses the role of the person whose message started the work, so an agent
handing off can never do more than that person could.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chat.mentions import project_slug
from app.models import Agent, Project, WorkspaceMember
from app.permissions import MANAGERS


def requester_role(db: Session, project: Project, user_id: int | None) -> str | None:
    """The workspace role of the person who posted the message, or None when no person did."""
    if user_id is None:
        return None
    return db.scalar(
        select(WorkspaceMember.role).where(
            WorkspaceMember.workspace_id == project.workspace_id, WorkspaceMember.user_id == user_id
        )
    )


def refusal(db: Session, source: Project, agent: Agent, role: str | None) -> str | None:
    """Why this agent can't be summoned into the source project, or None when it can."""
    if agent.project_id == source.id:
        return None
    target = db.get(Project, agent.project_id)
    mention = f"@{project_slug(target.name)}/{agent.handle}"
    if target.summons == "off":
        return f"{target.name} doesn't let other projects summon its agents, so {mention} didn't run."
    if target.summons == "managers" and role not in MANAGERS:
        return f"Only owners and admins can summon agents from {target.name}, so {mention} didn't run."
    return None
