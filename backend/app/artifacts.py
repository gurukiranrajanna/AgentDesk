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
