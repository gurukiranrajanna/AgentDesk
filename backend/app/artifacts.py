"""Artifact rules shared by the API and the chat (AD-22, AD-23)."""
from app.models import Artifact

# Where an artifact may go next. Any edit sends it back to draft (AD-93).
NEXT_STATES: dict[str, set[str]] = {
    "draft": {"reviewed"},
    "reviewed": {"approved", "draft"},
    "approved": {"draft"},
}


class StateError(ValueError):
    pass


def can_move(current: str, target: str) -> bool:
    return target in NEXT_STATES.get(current, set())


def move(artifact: Artifact, target: str) -> None:
    if artifact.state == target:
        return
    if not can_move(artifact.state, target):
        raise StateError(f"An artifact can't go from {artifact.state} to {target}.")
    artifact.state = target


def save_version(db, artifact: Artifact, content: str, agent_id: int | None = None):
    """Add the next version and make it current. Earlier versions stay as they were. The caller commits."""
    from sqlalchemy import func, select

    from app.models import ArtifactVersion

    last = db.scalar(select(func.max(ArtifactVersion.version_number)).where(ArtifactVersion.artifact_id == artifact.id))
    version = ArtifactVersion(
        artifact_id=artifact.id, version_number=(last or 0) + 1, content=content, created_by_agent_id=agent_id
    )
    db.add(version)
    db.flush()
    artifact.current_version_id = version.id
    return version
