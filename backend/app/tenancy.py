"""Workspace isolation (AD-36, AD-38).

Sign-in binds the database session to the user's current workspace. From then on every ORM query in that
session, including `session.get`, lazy loads and ORM updates and deletes, only sees rows of that workspace:
`install()` adds a filter for each table in `SCOPED` to every statement. A row from another workspace reads
as missing, so routes answer 404 without any check of their own.

Background work (agent runs, flows) binds its session to the workspace of the message or run it works on,
so an agent can't reach another workspace's projects either.

Every mapped table must be listed in `SCOPED` or in `INSTANCE_WIDE` (with the reason it isn't scoped). The
isolation tests fail when a new table is in neither list.
"""
from collections.abc import Callable

from sqlalchemy import event, select
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app import audit
from app.models import (
    Agent,
    Approval,
    Artifact,
    ArtifactVersion,
    AuditLogEntry,
    DiscordChannel,
    DiscordInstall,
    DiscordLinkCode,
    DiscordMember,
    DiscordRequest,
    Evaluation,
    Flow,
    LlmKey,
    MemoryFact,
    Message,
    Project,
    Run,
    Setting,
    SlackChannel,
    SlackInstall,
    SlackPost,
    SlackThread,
    Summon,
    Task,
    UsageRecord,
    User,
    Workflow,
    WorkflowRun,
    WorkflowStepRun,
    Workspace,
    WorkspaceInvite,
    WorkspaceMember,
)

WORKSPACE_KEY = audit.WORKSPACE_KEY


def _projects(ws: int):
    return select(Project.id).where(Project.workspace_id == ws)


# How each table belongs to a workspace: a filter for its rows, given the workspace id.
SCOPED: dict[type, Callable] = {
    Project: lambda ws: Project.workspace_id == ws,
    Agent: lambda ws: Agent.project_id.in_(_projects(ws)),
    Flow: lambda ws: Flow.project_id.in_(_projects(ws)),
    Workflow: lambda ws: Workflow.project_id.in_(_projects(ws)),
    WorkflowRun: lambda ws: WorkflowRun.project_id.in_(_projects(ws)),
    WorkflowStepRun: lambda ws: WorkflowStepRun.run_id.in_(
        select(WorkflowRun.id).where(WorkflowRun.project_id.in_(_projects(ws)))
    ),
    Task: lambda ws: Task.project_id.in_(_projects(ws)),
    Artifact: lambda ws: Artifact.project_id.in_(_projects(ws)),
    Message: lambda ws: Message.project_id.in_(_projects(ws)),
    MemoryFact: lambda ws: MemoryFact.project_id.in_(_projects(ws)),
    Approval: lambda ws: Approval.project_id.in_(_projects(ws)),
    Evaluation: lambda ws: Evaluation.project_id.in_(_projects(ws)),  # AD-160
    ArtifactVersion: lambda ws: ArtifactVersion.artifact_id.in_(
        select(Artifact.id).where(Artifact.project_id.in_(_projects(ws)))
    ),
    Run: lambda ws: Run.message_id.in_(select(Message.id).where(Message.project_id.in_(_projects(ws)))),
    WorkspaceInvite: lambda ws: WorkspaceInvite.workspace_id == ws,
    AuditLogEntry: lambda ws: AuditLogEntry.workspace_id == ws,
    Summon: lambda ws: Summon.workspace_id == ws,
    SlackInstall: lambda ws: SlackInstall.workspace_id == ws,
    DiscordInstall: lambda ws: DiscordInstall.workspace_id == ws,  # AD-156
    DiscordChannel: lambda ws: DiscordChannel.project_id.in_(_projects(ws)),
    DiscordMember: lambda ws: DiscordMember.install_id.in_(  # AD-157
        select(DiscordInstall.id).where(DiscordInstall.workspace_id == ws)
    ),
    DiscordLinkCode: lambda ws: DiscordLinkCode.workspace_id == ws,
    DiscordRequest: lambda ws: DiscordRequest.project_id.in_(_projects(ws)),
    SlackChannel: lambda ws: SlackChannel.project_id.in_(_projects(ws)),
    SlackThread: lambda ws: SlackThread.project_id.in_(_projects(ws)),
    SlackPost: lambda ws: SlackPost.install_id.in_(select(SlackInstall.id).where(SlackInstall.workspace_id == ws)),
}

# Tables that aren't filtered, and why.
INSTANCE_WIDE: dict[type, str] = {
    User: "an account can be in several workspaces; routes only show the signed-in user or members",
    LlmKey: "keys belong to a user, and every key route checks the key is the caller's",
    Workspace: "only reached through the caller's own memberships",
    WorkspaceMember: "sign-in reads all of a user's memberships to pick a workspace; routes filter by workspace",
    Setting: "spend cap and time zone are set per install for now",
    UsageRecord: "metering for the spend cap, which is per install for now",
}


def bind(db: Session, user_id: int | None, workspace_id: int) -> None:
    db.info[WORKSPACE_KEY] = workspace_id
    audit.set_actor(db, user_id, workspace_id)


def workspace_id(db: Session) -> int | None:
    return db.info.get(WORKSPACE_KEY)


def bind_to_message(db: Session, message_id: int) -> None:
    """For background work on one message: see only the workspace that message is in."""
    ws = db.scalar(select(Project.workspace_id).join(Message, Message.project_id == Project.id).where(Message.id == message_id))
    if ws is not None:
        db.info[WORKSPACE_KEY] = ws


def bind_to_run(db: Session, run_id: int) -> None:
    message_id = db.scalar(select(Run.message_id).where(Run.id == run_id))
    if message_id is not None:
        bind_to_message(db, message_id)


def bind_to_workflow_run(db: Session, run_id: int) -> None:
    """AD-49: background work on a workflow run sees only that run's workspace."""
    ws = db.scalar(
        select(Project.workspace_id).join(WorkflowRun, WorkflowRun.project_id == Project.id).where(WorkflowRun.id == run_id)
    )
    if ws is not None:
        db.info[WORKSPACE_KEY] = ws


def _scope(state: ORMExecuteState) -> None:
    ws = state.session.info.get(WORKSPACE_KEY)
    if ws is None or state.is_column_load or state.execution_options.get("unscoped"):
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    state.statement = state.statement.options(
        *(with_loader_criteria(cls, criteria(ws), include_aliases=True) for cls, criteria in SCOPED.items())
    )


_installed = False


def install() -> None:
    """Filter every ORM statement in a bound session by its workspace. Safe to call more than once."""
    global _installed
    if not _installed:
        event.listen(Session, "do_orm_execute", _scope)
        _installed = True
