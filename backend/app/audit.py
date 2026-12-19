"""Audit log (AD-74): every insert, update and delete is written to audit_log in the same transaction.

Who made a change comes from the database session: sign-in stores the user's id in `session.info` (see
`set_actor`). Changes with no signed-in user, such as an agent run or a flow, are logged with no user, which
reads as "AgentDesk". Only field names are logged, never values.
"""
from __future__ import annotations

import json

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from app.models import AuditLogEntry, Summon, UsageRecord, WorkflowRun, WorkflowStepRun

ACTOR_KEY = "audit_user_id"
WORKSPACE_KEY = "workspace_id"  # shared with app/tenancy.py

# The log itself, and spend metering that a run writes alongside its own (logged) change.
NOT_AUDITED = (AuditLogEntry, Summon, UsageRecord, WorkflowRun, WorkflowStepRun)  # logs of their own

_installed = False


def set_actor(session: Session, user_id: int | None, workspace_id: int | None = None) -> None:
    """Record who is making the changes in this session (and in which workspace, when known)."""
    session.info[ACTOR_KEY] = user_id
    if workspace_id is not None:
        session.info[WORKSPACE_KEY] = workspace_id


def _entity_id(obj) -> str:
    # New rows have their primary key by now but no identity key yet, so read the key columns themselves.
    return ",".join(str(v) for v in inspect(obj).mapper.primary_key_from_instance(obj))


def _changed_fields(obj) -> list[str]:
    state = inspect(obj)
    return sorted(attr.key for attr in state.mapper.column_attrs if state.attrs[attr.key].history.has_changes())


def _workspace_of(session: Session, obj) -> int | None:
    """The workspace a row belongs to: its own column, its project's, or the session's."""
    from app.models import Project, Workspace

    if isinstance(obj, Workspace):
        return obj.id
    ws = getattr(obj, "workspace_id", None)
    if ws is not None:
        return ws
    project_id = obj.id if isinstance(obj, Project) else getattr(obj, "project_id", None)
    if project_id is not None and "workspace_id" in Project.__table__.c:
        found = session.connection().execute(
            select(Project.__table__.c.workspace_id).where(Project.__table__.c.id == project_id)
        ).scalar()
        if found is not None:
            return found
    return session.info.get(WORKSPACE_KEY)


def _after_flush(session: Session, _flush_context) -> None:
    rows: list[dict] = []
    actor = session.info.get(ACTOR_KEY)

    def add(obj, action: str, fields: list[str]) -> None:
        if isinstance(obj, NOT_AUDITED):
            return
        rows.append(
            {
                "workspace_id": _workspace_of(session, obj),
                "user_id": actor,
                "action": action,
                "entity": obj.__table__.name,
                "entity_id": _entity_id(obj),
                "fields": json.dumps(fields),
            }
        )

    for obj in session.new:
        add(obj, "create", [c.key for c in inspect(obj).mapper.column_attrs])
    for obj in session.dirty:
        if session.is_modified(obj, include_collections=False):
            fields = _changed_fields(obj)
            if fields:
                add(obj, "update", fields)
    for obj in session.deleted:
        add(obj, "delete", [])
    if rows:
        from app.models import User, Workspace, utcnow

        # A row can't point at a workspace or user deleted in this same flush; the history keeps the rest.
        gone_ws = {o.id for o in session.deleted if isinstance(o, Workspace)}
        gone_users = {o.id for o in session.deleted if isinstance(o, User)}
        now = utcnow()
        for r in rows:
            r["created_at"] = now
            if r["workspace_id"] in gone_ws:
                r["workspace_id"] = None
            if r["user_id"] in gone_users:
                r["user_id"] = None
        session.connection().execute(AuditLogEntry.__table__.insert(), rows)


def install() -> None:
    """Hook the audit log into every ORM session. Safe to call more than once."""
    global _installed
    if not _installed:
        event.listen(Session, "after_flush", _after_flush)
        _installed = True
