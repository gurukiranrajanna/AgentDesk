"""Summoning an agent from another project, and who may (AD-42).

A project decides who may summon its agents from elsewhere in the workspace: anyone, only owners and
admins, or nobody. The check uses the role of the person whose message started the work, so an agent
handing off can never do more than that person could.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chat.mentions import project_slug
from app.models import Agent, Message, Project, Summon, WorkspaceMember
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


def record(
    db: Session,
    source: Project,
    agent: Agent,
    trigger: Message,
    user_id: int | None,
    outcome: str,
    reason: str = "",
    run_id: int | None = None,
) -> Summon | None:
    """AD-44: log a cross-project summon, run or refused. Does nothing for an agent in its own project.

    The caller commits. An agent's handoff is logged with the agent that handed off and the person whose
    message started the work.
    """
    if agent.project_id == source.id:
        return None
    target = db.get(Project, agent.project_id)
    by_agent = trigger.agent if trigger.sender_type == "agent" else None
    row = Summon(
        workspace_id=source.workspace_id,
        source_project_id=source.id,
        source_project_name=source.name,
        target_project_id=target.id,
        target_project_name=target.name,
        agent_id=agent.id,
        agent_handle=agent.handle,
        by_user_id=user_id,
        by_agent_id=by_agent.id if by_agent else None,
        by_agent_mention=_mention(db, by_agent, source) if by_agent else "",
        message_id=trigger.id,
        run_id=run_id,
        outcome=outcome,
        reason=reason,
    )
    db.add(row)
    return row


def _mention(db: Session, agent: Agent, seen_from: Project) -> str:
    """How an agent is written in the seen_from project: @handle at home, @project/handle elsewhere."""
    if agent.project_id == seen_from.id:
        return f"@{agent.handle}"
    return f"@{project_slug(db.get(Project, agent.project_id).name)}/{agent.handle}"
