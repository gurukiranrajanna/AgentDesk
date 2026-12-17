"""Workspaces and invites (AD-36): list and switch workspaces, see members, invite people and accept an invite."""
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Membership, current_membership, require_signed_in
from app.deps import get_db
from app.errors import ApiError, conflict, not_found
from app.models import User, Workspace, WorkspaceMember
from app.routes.auth import switch_workspace
from app.schemas import (
    CurrentWorkspace,
    InviteAccept,
    InviteCreate,
    InviteCreated,
    InvitePreview,
    MemberOut,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceUpdate,
)
from app.workspaces import accept_invite, create_workspace, find_invite, invite_status, is_member, memberships, new_invite

router = APIRouter(tags=["workspaces"])

MANAGERS = ("owner", "admin")


def _current_id(request: Request, db: Session, user: User) -> int | None:
    from app.auth import pick_membership

    data = request.state.session
    m = pick_membership(db, user.id, data.workspace_id)
    return m.workspace_id if m else None


def _out(db: Session, member: WorkspaceMember, current_id: int | None) -> WorkspaceOut:
    ws = db.get(Workspace, member.workspace_id)
    return WorkspaceOut(id=ws.id, name=ws.name, role=member.role, current=ws.id == current_id)


def _require_manager(m: Membership) -> None:
    if m.role not in MANAGERS:
        raise ApiError(403, "forbidden", "Only the workspace's owner or an admin can do this.")


@router.get("/api/workspaces", response_model=list[WorkspaceOut])
def list_workspaces(request: Request, db: Session = Depends(get_db), user: User = Depends(require_signed_in)):
    """The workspaces you're in, oldest first, marking the one you're working in."""
    current = _current_id(request, db, user)
    return [_out(db, m, current) for m in memberships(db, user.id)]


@router.post("/api/workspaces", response_model=WorkspaceOut, status_code=201)
def new_workspace(
    body: WorkspaceCreate, request: Request, response: Response,
    db: Session = Depends(get_db), user: User = Depends(require_signed_in),
):
    """Start a workspace. You're its owner, and you switch to it."""
    ws = create_workspace(db, user, body.name)
    db.commit()
    switch_workspace(request, response, ws.id)
    return WorkspaceOut(id=ws.id, name=ws.name, role="owner", current=True)


@router.post("/api/workspaces/{workspace_id}/switch", response_model=WorkspaceOut)
def switch(
    workspace_id: int, request: Request, response: Response,
    db: Session = Depends(get_db), user: User = Depends(require_signed_in),
):
    member = next((m for m in memberships(db, user.id) if m.workspace_id == workspace_id), None)
    if member is None:
        raise not_found("Workspace", workspace_id)
    switch_workspace(request, response, workspace_id)
    return _out(db, member, workspace_id)


@router.get("/api/workspace", response_model=CurrentWorkspace)
def read_current(db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    """The workspace you're working in, with its members."""
    ws = db.get(Workspace, m.workspace_id)
    rows = db.execute(
        select(WorkspaceMember, User).join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == ws.id).order_by(WorkspaceMember.id)
    ).all()
    members = [MemberOut(user_id=u.id, email=u.email, role=wm.role) for wm, u in rows]
    return CurrentWorkspace(id=ws.id, name=ws.name, role=m.role, members=members)


@router.patch("/api/workspace", response_model=CurrentWorkspace)
def rename_current(body: WorkspaceUpdate, db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    _require_manager(m)
    db.get(Workspace, m.workspace_id).name = body.name
    db.commit()
    return read_current(db, m)


@router.post("/api/workspace/invites", response_model=InviteCreated, status_code=201)
def invite(body: InviteCreate, db: Session = Depends(get_db), m: Membership = Depends(current_membership)):
    """Invite someone by email. The token is shown once: send it to them. It works for 7 days."""
    _require_manager(m)
    existing = db.scalar(select(User).where(User.email == body.email.lower()))
    if existing is not None and is_member(db, m.workspace_id, existing.id):
        raise conflict("That person is already in this workspace.")
    made, token = new_invite(db, m.workspace_id, body.email, body.role, m.user.id)
    db.commit()
    return InviteCreated(id=made.id, email=made.email, role=made.role, expires_at=made.expires_at, token=token)


@router.get("/api/invites/{token}", response_model=InvitePreview)
def preview_invite(token: str, db: Session = Depends(get_db)):
    """What an invite is for, so the sign-up page can show it. Works without signing in."""
    found = find_invite(db, token)
    if found is None:
        raise not_found("Invite", "with that token")
    return InvitePreview(
        workspace_name=found.workspace.name, email=found.email, role=found.role, status=invite_status(found)
    )


@router.post("/api/invites/accept", response_model=WorkspaceOut)
def accept(
    body: InviteAccept, request: Request, response: Response,
    db: Session = Depends(get_db), user: User = Depends(require_signed_in),
):
    """Join the workspace the invite is for, and switch to it. The invite must be to your email address."""
    found = find_invite(db, body.token)
    if found is None:
        raise not_found("Invite", "with that token")
    try:
        member = accept_invite(db, found, user)
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    db.commit()
    switch_workspace(request, response, member.workspace_id)
    return _out(db, member, member.workspace_id)
