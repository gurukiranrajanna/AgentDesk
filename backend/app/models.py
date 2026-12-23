"""ORM models. The schema follows the agreed V1 design in Jira AD-75."""
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # stored as naive UTC


SENDER_TYPES = ("user", "agent", "system")
RUN_KINDS = ("agent", "flow")
RUN_STATUSES = ("queued", "running", "done", "failed")
TASK_STATUSES = ("todo", "in_progress", "in_review", "done")
ARTIFACT_KINDS = ("doc", "code")
ARTIFACT_STATES = ("draft", "reviewed", "approved")
APPROVAL_STATUSES = ("pending", "approved", "rejected")
# AD-160: what the reviewer agent made of a reply. "unclear" when its answer had no verdict line.
VERDICTS = ("pass", "concern", "unclear", "error")
WORKSPACE_ROLES = ("owner", "admin", "member")
INVITE_ROLES = ("admin", "member")  # a workspace has one owner, who isn't invited
AUDIT_ACTIONS = ("create", "update", "delete")
# Who may summon a project's agents from another project (AD-42).
SUMMON_POLICIES = ("anyone", "managers", "off")
SUMMON_OUTCOMES = ("ran", "refused")
# A workflow run and each of its steps (AD-48). waiting means paused for the owner (AD-49).
WORKFLOW_RUN_STATUSES = ("running", "waiting", "done", "failed")
WORKFLOW_STEP_TYPES = ("agent", "webhook", "approval")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LlmKey(Base):
    """A bring-your-own LLM key. Only the encrypted value and the last four characters are stored."""

    __tablename__ = "llm_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40), default="anthropic")
    # AD-158: the model this key runs, and for Ollama the server address. NULL means the provider's default.
    model: Mapped[str | None] = mapped_column(String(120), default=None)
    base_url: Mapped[str | None] = mapped_column(String(300), default=None)
    encrypted_key: Mapped[str] = mapped_column(Text)
    last4: Mapped[str] = mapped_column(String(4))
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (CheckConstraint(_in("summons", SUMMON_POLICIES), name="summons"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # V2: every project belongs to one workspace (AD-36).
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    # NULL means the project uses the owner's default key (AD-68).
    llm_key_id: Mapped[int | None] = mapped_column(ForeignKey("llm_keys.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # AD-42: who may summon this project's agents from another project: anyone in the workspace, only
    # owners and admins, or nobody.
    summons: Mapped[str] = mapped_column(String(10), default="anyone", server_default="anyone")
    # AD-160: the agent that checks every other agent's reply before the owner reads it. NULL means off.
    evaluator_agent_id: Mapped[int | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL", use_alter=True), default=None
    )

    llm_key: Mapped["LlmKey | None"] = relationship()
    agents: Mapped[list["Agent"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True, foreign_keys="Agent.project_id"
    )


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("project_id", "handle", name="uq_agents_project_handle"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    handle: Mapped[str] = mapped_column(String(40))
    colour: Mapped[str] = mapped_column(String(7), default="#DDE8FB")
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    # AD-159: the agent's own key and model, so routine roles can run on a cheap or local model. NULL means
    # the project's key and that key's model, as before. The model only applies with the agent's own key.
    llm_key_id: Mapped[int | None] = mapped_column(ForeignKey("llm_keys.id", ondelete="SET NULL"), default=None)
    model: Mapped[str | None] = mapped_column(String(120), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    project: Mapped[Project] = relationship(back_populates="agents", foreign_keys=[project_id])


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (CheckConstraint(_in("sender_type", SENDER_TYPES), name="sender_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    sender_type: Mapped[str] = mapped_column(String(10))
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    # AD-42: the person who posted a "user" message. Summons check their role.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    # The task this message is about, if the owner chose one (AD-119).
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), index=True, default=None)
    # Set on the chat message that shows an approval card (AD-27).
    approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("approvals.id", ondelete="SET NULL", use_alter=True), default=None
    )
    # AD-58: the Slack thread this message belongs to, and its own Slack timestamp once it is in Slack.
    # A message from Slack has its ts from the start; a reply gets one when it is posted there.
    slack_thread_id: Mapped[int | None] = mapped_column(
        ForeignKey("slack_threads.id", ondelete="SET NULL", use_alter=True), index=True, default=None
    )
    slack_ts: Mapped[str | None] = mapped_column(String(32), default=None)
    # AD-157: the /agentdesk command this message came from or answers, and its own Discord message id once
    # it is in Discord. The command's own message is marked "command", so it is never posted back.
    discord_request_id: Mapped[int | None] = mapped_column(
        ForeignKey("discord_requests.id", ondelete="SET NULL", use_alter=True), index=True, default=None
    )
    discord_message_id: Mapped[str | None] = mapped_column(String(32), default=None)

    agent: Mapped[Agent | None] = relationship()
    # AD-160: the reviewer's verdict on this reply, if the project has a reviewer.
    evaluation: Mapped["Evaluation | None"] = relationship(
        primaryjoin="Message.id == foreign(Evaluation.message_id)", uselist=False, viewonly=True, lazy="selectin"
    )
    runs: Mapped[list["Run"]] = relationship(
        back_populates="message",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="Run.message_id",
    )


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(_in("kind", RUN_KINDS), name="kind"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
        CheckConstraint("depth >= 0 AND depth <= 3", name="depth"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # The message that started the run.
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    # The reply it produced, once it has one (AD-11).
    reply_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), index=True, default=None
    )
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(10), default="agent")
    depth: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="queued")
    input: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    # What the model call used and cost (AD-85). Cost is in micro-dollars.
    model: Mapped[str] = mapped_column(String(80), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_micros: Mapped[int] = mapped_column(Integer, default=0)
    # The task the run worked on, taken from the owner's message (AD-119).
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), index=True, default=None)
    # The flow a flow run called (AD-30).
    flow_id: Mapped[int | None] = mapped_column(
        ForeignKey("flows.id", ondelete="SET NULL", use_alter=True), index=True, default=None
    )
    # The workflow run a @flow message started, when the flow is one of the project's own workflows (AD-117).
    workflow_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("workflow_runs.id", ondelete="SET NULL", use_alter=True), index=True, default=None
    )

    message: Mapped[Message] = relationship(back_populates="runs", foreign_keys=[message_id])
    agent: Mapped[Agent | None] = relationship()

    @property
    def cost_usd(self) -> float:
        return round((self.cost_micros or 0) / 1_000_000, 6)


class Evaluation(Base):
    """A reviewer agent's verdict on another agent's reply (AD-160). It is never itself reviewed."""

    __tablename__ = "evaluations"
    __table_args__ = (CheckConstraint(_in("verdict", VERDICTS), name="verdict"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), unique=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    evaluator_agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    verdict: Mapped[str] = mapped_column(String(10))
    reasoning: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_micros: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class UsageRecord(Base):
    """One model call: its tokens, its estimated cost and when it happened (AD-73).

    Cost is kept in micro-dollars (millionths of a US dollar) so sums stay exact.
    The row is not owned by a project: deleting a project keeps its spend, so the
    daily cap can't be reset by deleting and recreating a project.
    """

    __tablename__ = "usage"
    __table_args__ = (
        CheckConstraint("tokens_in >= 0 AND tokens_out >= 0", name="tokens"),
        CheckConstraint("cost_micros >= 0", name="cost"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), index=True, default=None)
    llm_key_id: Mapped[int | None] = mapped_column(ForeignKey("llm_keys.id", ondelete="SET NULL"), default=None)
    model: Mapped[str] = mapped_column(String(80))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_micros: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class Setting(Base):
    """One owner setting, stored as text (AD-94). V1 has one owner, so no user column."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class MemoryFact(Base):
    """A fact a project's agents should remember (AD-70)."""

    __tablename__ = "memory_facts"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    content: Mapped[str] = mapped_column(Text)
    # The message the fact came from, if any.
    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Task(Base):
    """A piece of work in a project, with an owner agent and a status (AD-26)."""

    __tablename__ = "tasks"
    __table_args__ = (CheckConstraint(_in("status", TASK_STATUSES), name="status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="todo")
    owner_agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    owner: Mapped[Agent | None] = relationship()


class Artifact(Base):
    """A document or piece of code the team produces (AD-22). Versions are kept separately (AD-69)."""

    __tablename__ = "artifacts"
    __table_args__ = (
        CheckConstraint(_in("kind", ARTIFACT_KINDS), name="kind"),
        CheckConstraint(_in("state", ARTIFACT_STATES), name="state"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # One task can have many artifacts; an artifact belongs to at most one task.
    task_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"), index=True, default=None)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10), default="doc")
    state: Mapped[str] = mapped_column(String(10), default="draft")
    # The newest saved version (AD-69).
    current_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("artifact_versions.id", ondelete="SET NULL", use_alter=True), default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    current_version: Mapped["ArtifactVersion | None"] = relationship(foreign_keys=[current_version_id], post_update=True)

    @property
    def current_version_number(self) -> int | None:
        return self.current_version.version_number if self.current_version else None

    @property
    def content(self) -> str:
        return self.current_version.content if self.current_version else ""


class ArtifactVersion(Base):
    """One saved version of an artifact; earlier versions are never changed (AD-69)."""

    __tablename__ = "artifact_versions"
    __table_args__ = (UniqueConstraint("artifact_id", "version_number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    artifact_id: Mapped[int] = mapped_column(ForeignKey("artifacts.id", ondelete="CASCADE"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    created_by_agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Approval(Base):
    """Something an agent or flow wants the owner to sign off (AD-71)."""

    __tablename__ = "approvals"
    __table_args__ = (CheckConstraint(_in("status", APPROVAL_STATUSES), name="status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    requested_by_agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    # Set when approving moves an artifact to approved (AD-23).
    artifact_id: Mapped[int | None] = mapped_column(ForeignKey("artifacts.id", ondelete="CASCADE"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    # AD-59: who decided, and where: "web" or "slack". Older decisions have neither.
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    decided_via: Mapped[str | None] = mapped_column(String(10), default=None)
    # AD-161: what kind of step this is and why it needed approval, for the card. Older requests have neither.
    action_type: Mapped[str | None] = mapped_column(String(40), default=None)
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    decided_by: Mapped["User | None"] = relationship(lazy="joined")
    # AD-160: the reviewer's verdict on the reply that asked for this approval.
    evaluation: Mapped["Evaluation | None"] = relationship(
        primaryjoin="Approval.run_id == foreign(Evaluation.run_id)", uselist=False, viewonly=True, lazy="selectin"
    )

    @property
    def decided_by_email(self) -> str | None:
        return self.decided_by.email if self.decided_by else None


class Flow(Base):
    """A saved n8n webhook a project can run as @flow:name (AD-72)."""

    __tablename__ = "flows"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    webhook_url: Mapped[str] = mapped_column(String(2000))
    enabled: Mapped[bool] = mapped_column(default=True)
    description: Mapped[str] = mapped_column(Text, default="")
    # Input names, as JSON text, shown in the launcher (AD-120).
    inputs: Mapped[str] = mapped_column(Text, default="[]")
    # A flow with a real-world effect waits for the owner's approval before each run (AD-76).
    needs_approval: Mapped[bool] = mapped_column(default=True)
    # AD-34: include the task board in the payload (the standup reads it).
    send_board: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    @property
    def handle(self) -> str:
        return f"@flow:{self.name}"

    @property
    def input_list(self) -> list[dict]:
        import json

        try:
            value = json.loads(self.inputs or "[]")
        except ValueError:
            return []
        return value if isinstance(value, list) else []


class Workspace(Base):
    """A team's space. In V2 a workspace owns projects and has members (AD-74)."""

    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    created_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    members: Mapped[list["WorkspaceMember"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan", passive_deletes=True
    )


class WorkspaceMember(Base):
    """A user's place in a workspace, with their role (AD-74)."""

    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_members_workspace_user"),
        CheckConstraint(_in("role", WORKSPACE_ROLES), name="role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="member")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship()


class AuditLogEntry(Base):
    """One change to the data: who made it, what kind of row, and which fields (AD-74).

    Written automatically for every insert, update and delete (app/audit.py). It names the fields that
    changed but never their values, so passwords, keys and message text don't end up here.
    """

    __tablename__ = "audit_log"
    __table_args__ = (CheckConstraint(_in("action", AUDIT_ACTIONS), name="action"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Kept when the workspace or user is deleted, so the history stays readable.
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id", ondelete="SET NULL"), index=True, default=None)
    # Empty when AgentDesk itself made the change (an agent run, a flow, a migration).
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True, default=None)
    action: Mapped[str] = mapped_column(String(10))
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(60))
    # JSON list of the changed field names.
    fields: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class WorkspaceInvite(Base):
    """An invite to join a workspace (AD-36). Only a hash of the invite token is stored."""

    __tablename__ = "workspace_invites"
    __table_args__ = (CheckConstraint(_in("role", INVITE_ROLES), name="role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(10), default="member")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime] = mapped_column()
    accepted_at: Mapped[datetime | None] = mapped_column(default=None)
    accepted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(default=None)

    workspace: Mapped[Workspace] = relationship()


class Summon(Base):
    """One agent summoned from another project, run or refused (AD-44).

    It names both projects, so each project's log shows it. Names are copied in, so the log still reads
    after a project or agent is deleted.
    """

    __tablename__ = "summons"
    __table_args__ = (CheckConstraint(_in("outcome", SUMMON_OUTCOMES), name="outcome"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    # Where the request was made, and the project whose agent was summoned.
    source_project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True, default=None
    )
    source_project_name: Mapped[str] = mapped_column(String(120))
    target_project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True, default=None
    )
    target_project_name: Mapped[str] = mapped_column(String(120))
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), index=True, default=None)
    agent_handle: Mapped[str] = mapped_column(String(32))
    # Who asked: the person whose message started the work, and the agent that handed off, if one did.
    by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    by_agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    by_agent_mention: Mapped[str] = mapped_column(String(160), default="")  # as seen from the source
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"), default=None)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), default=None)
    outcome: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class Workflow(Base):
    """A project's own multi-step workflow, run as @flow:name once published (AD-47).

    ``definition`` is the draft the builder edits; ``published_definition`` is what chat runs. Both are
    JSON written by app.workflows.definition.
    """

    __tablename__ = "workflows"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text, default="")
    definition: Mapped[str] = mapped_column(Text, default='{"inputs":[],"steps":[]}')
    published_definition: Mapped[str | None] = mapped_column(Text, default=None)
    published_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    @property
    def handle(self) -> str:
        return f"@flow:{self.name}"


class WorkflowRun(Base):
    """One run of a workflow: the definition it ran, the inputs it was given and how it ended (AD-48).

    The definition is copied in, so a run reads the same after the workflow is edited or deleted.
    """

    __tablename__ = "workflow_runs"
    __table_args__ = (CheckConstraint(_in("status", WORKFLOW_RUN_STATUSES), name="status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    workflow_id: Mapped[int | None] = mapped_column(
        ForeignKey("workflows.id", ondelete="SET NULL"), index=True, default=None
    )
    workflow_name: Mapped[str] = mapped_column(String(40))
    definition: Mapped[str] = mapped_column(Text)
    inputs: Mapped[str] = mapped_column(Text, default="{}")  # JSON: input name -> value
    status: Mapped[str] = mapped_column(String(10), default="running")
    test: Mapped[bool] = mapped_column(default=False)  # a test run from the builder, not from chat
    # The chat message that started it, if chat did, and who sent it.
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"), default=None)
    started_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    output: Mapped[str] = mapped_column(Text, default="")  # the last step's output, once done
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)

    steps: Mapped[list["WorkflowStepRun"]] = relationship(
        back_populates="run", order_by="WorkflowStepRun.id", cascade="all, delete-orphan", passive_deletes=True
    )


class WorkflowStepRun(Base):
    """One attempt at one step of a workflow run (AD-48). A retried step gets a new row (AD-50)."""

    __tablename__ = "workflow_step_runs"
    __table_args__ = (
        CheckConstraint(_in("status", WORKFLOW_RUN_STATUSES), name="status"),
        CheckConstraint(_in("step_type", WORKFLOW_STEP_TYPES), name="step_type"),
        CheckConstraint("attempt >= 1", name="attempt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("workflow_runs.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)  # 0 for the first step
    step_id: Mapped[str] = mapped_column(String(32))
    step_type: Mapped[str] = mapped_column(String(10))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(10), default="running")
    input: Mapped[str] = mapped_column(Text, default="")  # the step's text with references filled in
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    # An agent step's model call (AD-85 style). Cost is in micro-dollars.
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"), default=None)
    model: Mapped[str] = mapped_column(String(80), default="")
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_micros: Mapped[int] = mapped_column(Integer, default=0)
    # The owner's approval an approval step waits on (AD-49).
    approval_id: Mapped[int | None] = mapped_column(
        ForeignKey("approvals.id", ondelete="SET NULL"), index=True, default=None
    )
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)

    run: Mapped[WorkflowRun] = relationship(back_populates="steps")

    @property
    def cost_usd(self) -> float:
        return round((self.cost_micros or 0) / 1_000_000, 6)


SLACK_INSTALL_STATUSES = ("active", "broken")


class SlackInstall(Base):
    """The Slack workspace connected to an AgentDesk workspace (AD-57).

    One Slack workspace per AgentDesk workspace. The bot token is stored encrypted with the master key,
    like an LLM key (AD-15), and never leaves the server.
    """

    __tablename__ = "slack_installs"
    __table_args__ = (CheckConstraint(_in("status", SLACK_INSTALL_STATUSES), name="status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    team_id: Mapped[str] = mapped_column(String(32), unique=True)
    team_name: Mapped[str] = mapped_column(String(120), default="")
    bot_user_id: Mapped[str] = mapped_column(String(32), default="")
    encrypted_token: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(Text, default="")
    # broken means Slack refused the token (the app was removed, or the token revoked); error says what Slack said.
    status: Mapped[str] = mapped_column(String(10), default="active")
    error: Mapped[str] = mapped_column(Text, default="")
    installed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # AD-61: the channel that hears about new approvals and finished workflow runs, and since when.
    notify_channel_id: Mapped[str | None] = mapped_column(String(32), default=None)
    notify_channel_name: Mapped[str] = mapped_column(String(120), default="")
    notify_since: Mapped[datetime | None] = mapped_column(default=None)


class SlackPost(Base):
    """Something AgentDesk posted to the notify channel (AD-61), so each thing is posted once.

    kind is "approval" or "workflow_run"; ref_id is that row's id. ts is Slack's id for the post, used to
    update an approval's post once it is decided.
    """

    __tablename__ = "slack_posts"
    __table_args__ = (UniqueConstraint("install_id", "kind", "ref_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    install_id: Mapped[int] = mapped_column(ForeignKey("slack_installs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    ref_id: Mapped[int] = mapped_column(Integer)
    channel_id: Mapped[str] = mapped_column(String(32))
    ts: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SlackChannel(Base):
    """A Slack channel linked to a project (AD-58): an @AgentDesk mention there goes to that project's agents.

    A project has at most one channel and a channel belongs to one project, so a mention has one place to go.
    """

    __tablename__ = "slack_channels"
    __table_args__ = (UniqueConstraint("install_id", "channel_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    install_id: Mapped[int] = mapped_column(ForeignKey("slack_installs.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[str] = mapped_column(String(32))
    channel_name: Mapped[str] = mapped_column(String(120), default="")
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SlackThread(Base):
    """A Slack thread that is also a conversation in a project's chat (AD-58, AD-60).

    thread_ts is the Slack timestamp of the thread's first message, which Slack uses as the thread's id.
    """

    __tablename__ = "slack_threads"
    __table_args__ = (UniqueConstraint("install_id", "channel_id", "thread_ts"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    install_id: Mapped[int] = mapped_column(ForeignKey("slack_installs.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[str] = mapped_column(String(32))
    thread_ts: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


DISCORD_INSTALL_STATUSES = ("active", "broken")


class DiscordInstall(Base):
    """The Discord server connected to an AgentDesk workspace (AD-156).

    The bot itself is the server's (AGENTDESK_DISCORD_ settings); this is which Discord server it answers for
    this workspace. One Discord server per AgentDesk workspace, so a command there has one place to go.
    """

    __tablename__ = "discord_installs"
    __table_args__ = (CheckConstraint(_in("status", DISCORD_INSTALL_STATUSES), name="status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    guild_id: Mapped[str] = mapped_column(String(32), unique=True)
    guild_name: Mapped[str] = mapped_column(String(120), default="")
    # broken means Discord refused the bot (its token was reset, or it was removed from the server).
    status: Mapped[str] = mapped_column(String(10), default="active")
    error: Mapped[str] = mapped_column(Text, default="")
    installed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class DiscordChannel(Base):
    """A Discord channel linked to a project (AD-156): /agentdesk there goes to that project's agents."""

    __tablename__ = "discord_channels"
    __table_args__ = (UniqueConstraint("install_id", "channel_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    install_id: Mapped[int] = mapped_column(ForeignKey("discord_installs.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[str] = mapped_column(String(32))
    channel_name: Mapped[str] = mapped_column(String(120), default="")
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class DiscordMember(Base):
    """A Discord account linked to an AgentDesk member (AD-157).

    Discord doesn't give bots anyone's email, so a member links their account once: AgentDesk shows them a
    short code and they type /agentdesk link with it in Discord. Their messages then come in as theirs, with
    their role.
    """

    __tablename__ = "discord_members"
    __table_args__ = (
        UniqueConstraint("install_id", "discord_user_id", name="uq_discord_members_install_id"),
        UniqueConstraint("install_id", "user_id", name="uq_discord_members_install_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    install_id: Mapped[int] = mapped_column(ForeignKey("discord_installs.id", ondelete="CASCADE"), index=True)
    discord_user_id: Mapped[str] = mapped_column(String(32))
    discord_username: Mapped[str] = mapped_column(String(120), default="")
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class DiscordLinkCode(Base):
    """A short-lived code a member types in Discord to link their account (AD-157). Only its hash is kept."""

    __tablename__ = "discord_link_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column()


class DiscordRequest(Base):
    """One use of /agentdesk ask (AD-157): where the replies go back to.

    Discord lets the interaction's own token edit the first answer and add follow-ups for 15 minutes. The
    token is stored encrypted. After that, replies are posted to the channel by the bot instead.
    """

    __tablename__ = "discord_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    install_id: Mapped[int] = mapped_column(ForeignKey("discord_installs.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[str] = mapped_column(String(32))
    interaction_id: Mapped[str] = mapped_column(String(32), unique=True)
    encrypted_token: Mapped[str] = mapped_column(Text)
    question: Mapped[str] = mapped_column(Text, default="")
    answered: Mapped[bool] = mapped_column(default=False)  # the first answer replaced "thinking..."
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
