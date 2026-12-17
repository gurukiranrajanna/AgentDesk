"""Roles and what each can do in a workspace (AD-39).

Everyone in a workspace can read its projects, chat with agents, and work on tasks, artifacts and memory.
The steps below need more than a member's role. Use `require("approve")` as a route dependency.
"""
from typing import Literal

from fastapi import Depends

from app.auth import Membership, current_membership
from app.errors import ApiError

Permission = Literal[
    "approve",  # approve or reject a pending approval, such as an artifact's sign-off
    "edit_agents",  # add, change or remove agents
    "edit_flows",  # add, change or remove flows (they call outside webhooks)
    "delete_projects",
    "manage_workspace",  # rename the workspace, invite people, remove members
    "change_settings",  # the spend cap and time zone
    "change_roles",  # make someone an owner, admin or member
    "run_backups",
]

MANAGERS = frozenset({"owner", "admin"})

ALLOWED: dict[str, frozenset[str]] = {
    "approve": MANAGERS,
    "edit_agents": MANAGERS,
    "edit_flows": MANAGERS,
    "delete_projects": MANAGERS,
    "manage_workspace": MANAGERS,
    "change_settings": MANAGERS,
    "change_roles": frozenset({"owner"}),
    "run_backups": frozenset({"owner"}),
}

WHAT = {
    "approve": "approve or reject",
    "edit_agents": "add, change or remove agents",
    "edit_flows": "add, change or remove flows",
    "delete_projects": "delete projects",
    "manage_workspace": "manage this workspace",
    "change_settings": "change settings",
    "change_roles": "change roles",
    "run_backups": "run backups",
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
