"""Roles and what each can do in a workspace (AD-39).

Everyone in a workspace can read its projects, chat with agents, and work on tasks, artifacts and memory.
The steps below need more than a member's role. Use `require("approve")` as a route dependency.
Install-wide steps (backups, the spend cap and time zone) need the install admin instead (AD-38).
"""
from typing import Literal

from fastapi import Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import Membership, current_membership, require_owner
from app.deps import get_db
from app.errors import ApiError
from app.models import User

Permission = Literal[
    "approve",  # approve or reject a pending approval, such as an artifact's sign-off
    "edit_agents",  # add, change or remove agents
    "edit_flows",  # add, change or remove flows (they call outside webhooks)
    "delete_projects",
    "manage_workspace",  # rename the workspace, invite people, remove members
    "change_roles",  # make someone an owner, admin or member
]

MANAGERS = frozenset({"owner", "admin"})

ALLOWED: dict[str, frozenset[str]] = {
    "approve": MANAGERS,
    "edit_agents": MANAGERS,
    "edit_flows": MANAGERS,
    "delete_projects": MANAGERS,
    "manage_workspace": MANAGERS,
    "change_roles": frozenset({"owner"}),
}

WHAT = {
    "approve": "approve or reject",
    "edit_agents": "add, change or remove agents",
    "edit_flows": "add, change or remove flows",
    "delete_projects": "delete projects",
    "manage_workspace": "manage this workspace",
    "change_roles": "change roles",
}


def can(role: str, permission: str) -> bool:
    return role in ALLOWED[permission]


def permissions_for(role: str) -> list[str]:
    return [p for p in ALLOWED if can(role, p)]


def forbidden(m: Membership, permission: str) -> ApiError:
    who = "an owner" if ALLOWED[permission] == {"owner"} else "an owner or admin"
    return ApiError(403, "forbidden", f"Only {who} can {WHAT[permission]}. Your role here is {m.role}.")


def check(m: Membership, permission: str) -> None:
    if not can(m.role, permission):
        raise forbidden(m, permission)


def require(permission: Permission):
    """A route dependency: the signed-in member's role must allow `permission`."""

    def dependency(m: Membership = Depends(current_membership)) -> Membership:
        check(m, permission)
        return m

    dependency.__name__ = f"require_{permission}"
    return dependency


def is_install_admin(db: Session, user: User) -> bool:
    """AD-38: the account made at first-run setup runs the install itself: its backups and install-wide settings."""
    return user.id == db.scalar(select(func.min(User.id)))


def require_install_admin(db: Session = Depends(get_db), user: User = Depends(require_owner)) -> User:
    """A route dependency for steps that touch the whole install, every workspace in it."""
    if not is_install_admin(db, user):
        raise ApiError(403, "forbidden", "Only the account that set up this AgentDesk can do this.")
    return user
