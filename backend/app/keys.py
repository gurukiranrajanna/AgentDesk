"""Which LLM key a project uses (AD-68). Encryption itself is AD-15."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LlmKey, Project


def key_for_project(session: Session, project: Project) -> LlmKey | None:
    """The project's own key if it has one, otherwise the owner's default key."""
    if project.llm_key_id is not None:
        return session.get(LlmKey, project.llm_key_id)
    return session.scalars(select(LlmKey).where(LlmKey.is_default.is_(True)).limit(1)).first()
