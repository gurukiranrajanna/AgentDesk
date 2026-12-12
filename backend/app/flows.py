"""Saved n8n flows a project can run as @flow:name (AD-72)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Flow


class FlowUnavailable(Exception):
    """The flow can't be launched; message says why in plain words."""

    def __init__(self, name: str, reason: str):
        self.name = name
        self.reason = reason
        super().__init__(f"Flow '{name}' can't run: {reason}")


def get_flow(db: Session, project_id: int, name: str) -> Flow | None:
    return db.scalar(select(Flow).where(Flow.project_id == project_id, Flow.name == name))


def launchable(db: Session, project_id: int, name: str) -> Flow:
    """Return the flow if it can run now, else raise FlowUnavailable."""
    flow = get_flow(db, project_id, name)
    if flow is None:
        raise FlowUnavailable(name, "no flow with that name in this project")
    if not flow.enabled:
        raise FlowUnavailable(name, "it is turned off")
    return flow
