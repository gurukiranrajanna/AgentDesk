"""Which LLM key a project or agent uses (AD-68, AD-159). Encryption itself is AD-15."""
from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Agent, LlmKey, Project, WorkspaceMember
from app.runners.base import Target


def key_for_project(session: Session, project: Project) -> LlmKey | None:
    """The project's own key if it has one, otherwise the default key of its workspace's first owner.

    AD-38: never another workspace's key, so one workspace's agents can't spend someone else's money.
    """
    if project.llm_key_id is not None:
        return session.get(LlmKey, project.llm_key_id)
    first_owner = (
        select(WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == project.workspace_id, WorkspaceMember.role == "owner")
        .order_by(WorkspaceMember.id)
        .limit(1)
        .scalar_subquery()
    )
    return session.scalars(
        select(LlmKey).where(LlmKey.user_id == first_owner, LlmKey.is_default.is_(True)).limit(1)
    ).first()


def target_for(key: LlmKey) -> Target:
    """The provider, model and server address a key runs on (AD-158)."""
    return Target(provider=key.provider, model=key.model or "", base_url=key.base_url or "")


def key_for_agent(session: Session, project: Project, agent: Agent) -> LlmKey | None:
    """The agent's own key if it has one whose owner is still in the project's workspace, else the project's key.

    AD-159: someone who has left the workspace no longer pays for its agents, so their key is skipped.
    """
    if agent.llm_key_id is not None:
        key = session.get(LlmKey, agent.llm_key_id)
        if key is not None and _in_workspace(session, key.user_id, project.workspace_id):
            return key
    return key_for_project(session, project)


def target_for_agent(key: LlmKey, agent: Agent) -> Target:
    """The key's target, with the agent's own model when the agent runs on its own key (AD-159)."""
    target = target_for(key)
    if agent.llm_key_id == key.id and agent.model:
        return replace(target, model=agent.model)
    return target


def _in_workspace(session: Session, user_id: int, workspace_id: int) -> bool:
    return session.scalar(
        select(WorkspaceMember.id).where(WorkspaceMember.user_id == user_id, WorkspaceMember.workspace_id == workspace_id)
    ) is not None
