"""Which LLM key a project uses (AD-68). Encryption itself is AD-15."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LlmKey, Project, WorkspaceMember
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
