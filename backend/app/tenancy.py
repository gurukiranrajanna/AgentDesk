"""Which workspace a request works in (AD-36).

Sign-in binds the database session to the user's current workspace. Code that looks up rows for a request
asks `workspace_id(db)` and only returns rows from that workspace. Background work (agent runs, flows,
backups) uses its own sessions with no workspace bound and works from ids a request already checked.
"""
from sqlalchemy.orm import Session

from app import audit

WORKSPACE_KEY = audit.WORKSPACE_KEY


def bind(db: Session, user_id: int, workspace_id: int) -> None:
    db.info[WORKSPACE_KEY] = workspace_id
    audit.set_actor(db, user_id, workspace_id)


def workspace_id(db: Session) -> int | None:
    return db.info.get(WORKSPACE_KEY)
