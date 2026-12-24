"""Pydantic v2 request and response models."""
import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator

from app.chat.mentions import project_slug
from app.providers import PROVIDER_IDS


class In(BaseModel):
    """Base for request bodies: unknown fields are refused and strings are trimmed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Credentials(In):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class OwnerSetup(In):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)


class SignUp(In):
    """AD-37: make an account. With an invite token, you join that workspace; without one, you get your own."""

    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    invite_token: str | None = Field(default=None, min_length=1, max_length=200)


class Me(Out):
    id: int
    email: str


class AuthStatus(BaseModel):
    setup_needed: bool
    signed_in: bool
    signup: Literal["invite", "open"] = "invite"


class ProjectCreate(In):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class ProjectUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    # Point the project at one of the owner's keys; null goes back to the default key.
    llm_key_id: int | None = None
    # AD-42: who may summon this project's agents from other projects. Owners and admins change it.
    summons: Literal["anyone", "managers", "off"] | None = None
    # AD-160: the agent that reviews other agents' replies; null turns the reviewer off.
    evaluator_agent_id: int | None = None


class ProjectOut(Out):
    id: int
    name: str
    description: str
    llm_key_id: int | None
    created_at: datetime
    summons: str = "anyone"
    evaluator_agent_id: int | None = None

    @computed_field
    @property
    def slug(self) -> str:
        """How other projects mention this one: @slug/agent (AD-41)."""
        return project_slug(self.name)


HANDLE_PATTERN = r"^[a-z][a-z0-9_-]{0,31}$"
COLOUR_PATTERN = r"^#[0-9A-Fa-f]{6}$"
# Model names as providers write them: gpt-6.2-sol, models/gemini-3.8-flash, llama3.2:8b, openai/gpt-6-luna.
MODEL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$"
RESERVED_HANDLES = {"flow", "all", "everyone", "system", "owner", "me"}


def _clean_handle(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().lstrip("@").lower()
    if value in RESERVED_HANDLES:
        raise ValueError(f"@{value} is reserved")
    return value


class AgentCreate(In):
    name: str = Field(min_length=1, max_length=80)
    handle: str = Field(pattern=HANDLE_PATTERN)
    colour: str = Field(default="#DDE8FB", pattern=COLOUR_PATTERN)
    system_prompt: str = Field(default="", max_length=20000)
    # AD-159: one of your own keys, and optionally a model for it. Neither means the project's key and model.
    llm_key_id: int | None = None
    model: str | None = Field(default=None, max_length=120, pattern=MODEL_PATTERN)

    @field_validator("handle", mode="before")
    @classmethod
    def _handle(cls, v):
        return _clean_handle(v) if isinstance(v, str) else v


class AgentUpdate(In):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    handle: str | None = Field(default=None, pattern=HANDLE_PATTERN)
    colour: str | None = Field(default=None, pattern=COLOUR_PATTERN)
    system_prompt: str | None = Field(default=None, max_length=20000)
    # AD-159: send null to go back to the project's key and model.
    llm_key_id: int | None = None
    model: str | None = Field(default=None, max_length=120, pattern=MODEL_PATTERN)

    @field_validator("handle", mode="before")
    @classmethod
    def _handle(cls, v):
        return _clean_handle(v) if isinstance(v, str) else v


class RunsOn(BaseModel):
    """The provider and model an agent runs on right now, and whether it costs money (AD-159)."""

    provider: str
    provider_name: str
    model: str
    paid: bool
    source: Literal["agent", "project"]  # the agent's own key, or the project's


class AgentOut(Out):
    id: int
    project_id: int
    name: str
    handle: str
    colour: str
    system_prompt: str
    llm_key_id: int | None = None
    model: str | None = None
    runs_on: RunsOn | None = None  # None when no key is set yet
    created_at: datetime


class DirectoryAgent(BaseModel):
    """An agent anywhere in the workspace, with how to mention it from another project (AD-41)."""

    id: int
    name: str
    handle: str
    colour: str
    project_id: int
    project_name: str
    mention: str  # @project-slug/handle


class SummonOut(BaseModel):
    """One agent summoned across projects, run or refused: who asked, from where, and when (AD-44)."""

    id: int
    created_at: datetime
    outcome: str  # ran | refused
    reason: str
    source_project_id: int | None
    source_project_name: str
    target_project_id: int | None
    target_project_name: str
    agent_id: int | None
    agent_mention: str  # @target-slug/handle
    by_user: str | None  # the email of the person whose message started the work
    by_agent: str  # the agent that handed off, as written in the source project; "" when a person asked
    message_id: int | None
    run_id: int | None


class SummonPage(BaseModel):
    """A page of the workspace's summon log, newest first (AD-118)."""

    items: list[SummonOut]
    next_before_id: int | None  # pass as before_id for the next page; None on the last page
    timezone: str  # the time zone the from and to dates were read in


# AD-158: the providers an owner can add a key for (app/providers.py).
PROVIDER_PATTERN = "^(" + "|".join(PROVIDER_IDS) + ")$"


class KeyCreate(In):
    provider: str = Field(default="anthropic", pattern=PROVIDER_PATTERN)
    # Ollama takes no key; every other provider needs one (checked in the route).
    api_key: str = Field(default="", max_length=500, repr=False)
    model: str | None = Field(default=None, max_length=120, pattern=MODEL_PATTERN)
    base_url: str | None = Field(default=None, max_length=300)
    is_default: bool = True


class KeyUpdate(In):
    """Change the model a saved key runs, without typing the key again (AD-158)."""

    model: str = Field(min_length=1, max_length=120, pattern=MODEL_PATTERN)


class KeyOut(Out):
    """What the browser sees: never the key, only its last four characters."""

    id: int
    provider: str
    model: str  # the model it runs: the owner's choice or the provider's default
    base_url: str | None  # Ollama's server address; None for providers on the internet
    last4: str
    is_default: bool
    created_at: datetime


class ProviderOut(Out):
    """One provider the Settings page offers (AD-158)."""

    id: str
    name: str
    default_model: str
    needs_key: bool
    takes_base_url: bool
    default_base_url: str
    available: bool  # false for Ollama on a hosted server, which can't reach the owner's computer
    free: bool = False  # AD-159: runs cost nothing, so the agent editor can say which agents spend money


class KeyTestError(Out):
    code: str
    message: str


class KeyTestResult(Out):
    """Outcome of the Test key action (AD-16). A failed test is a result, not an HTTP error."""

    ok: bool
    model: str | None = None
    error: KeyTestError | None = None


class MessageCreate(In):
    content: str = Field(min_length=1, max_length=20000)
    # Link the message, and the agent runs it starts, to a task (AD-119).
    task_id: int | None = Field(default=None, ge=1)
    # AD-60: reply in a Slack thread of this project; the message is posted there too.
    slack_thread_id: int | None = Field(default=None, ge=1)


class EvaluationOut(Out):
    """A reviewer agent's verdict on a reply (AD-160)."""

    verdict: Literal["pass", "concern", "unclear", "error"]
    reasoning: str
    evaluator_agent_id: int | None
    model: str


class MessageOut(Out):
    id: int
    project_id: int
    sender_type: str
    agent_id: int | None
    user_id: int | None = None
    content: str
    created_at: datetime
    task_id: int | None
    approval_id: int | None
    slack_thread_id: int | None = None  # AD-60: the message is part of a Slack thread
    evaluation: EvaluationOut | None = None  # AD-160: the reviewer's verdict on an agent reply


class MessagePage(BaseModel):
    """One page of a project's messages, newest first (AD-88)."""

    items: list[MessageOut]
    next_cursor: int | None = Field(
        description="Pass as `before` to get the next, older page. Null when there are no older messages."
    )


class RunOut(Out):
    id: int
    message_id: int
    reply_message_id: int | None
    agent_id: int | None
    kind: str
    depth: int
    status: str
    input: str
    output: str
    error: str
    started_at: datetime | None
    finished_at: datetime | None
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    task_id: int | None
    flow_id: int | None = None
    workflow_run_id: int | None = None


def _known_zone(value: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Use a time zone name such as Asia/Kolkata or UTC.") from None
    return value


class SettingsUpdate(In):
    """Send only what changes. A cap of null removes the cap (AD-94)."""

    daily_spend_cap_usd: float | None = Field(default=None, ge=0, le=10_000)
    timezone: str | None = Field(default=None, min_length=1, max_length=60)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        return None if v is None else _known_zone(v)


class SettingsOut(BaseModel):
    daily_spend_cap_usd: float | None
    timezone: str
    spend_today_usd: float


class MemoryFactCreate(In):
    content: str = Field(min_length=1, max_length=1000)


class MemoryFactOut(Out):
    id: int
    project_id: int
    content: str
    source_message_id: int | None
    created_at: datetime


TaskStatus = Literal["todo", "in_progress", "in_review", "done"]


class TaskCreate(In):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=20000)
    status: TaskStatus = "todo"
    owner_agent_id: int | None = Field(default=None, ge=1)


class TaskUpdate(In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=20000)
    status: TaskStatus | None = None
    owner_agent_id: int | None = Field(default=None, ge=1)


class TaskOut(Out):
    id: int
    project_id: int
    title: str
    description: str
    status: str
    owner_agent_id: int | None
    created_at: datetime
    updated_at: datetime


class TaskDetail(TaskOut):
    """One task with the agent runs that worked on it (AD-119) and its artifacts (AD-93)."""

    runs: list[RunOut]
    artifacts: list["ArtifactOut"] = []


ArtifactKind = Literal["doc", "code"]
ArtifactState = Literal["draft", "reviewed", "approved"]


class ArtifactCreate(In):
    title: str = Field(min_length=1, max_length=200)
    kind: ArtifactKind = "doc"
    task_id: int | None = Field(default=None, ge=1)
    content: str = Field(default="", max_length=500_000)


class ArtifactUpdate(In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    task_id: int | None = Field(default=None, ge=1)


class ArtifactStateChange(In):
    state: ArtifactState


class ArtifactStateResult(BaseModel):
    """The artifact after the change, and the approval opened when it asked to be approved (AD-23)."""

    artifact: "ArtifactDetail"
    approval_id: int | None = None


class VersionCreate(In):
    content: str = Field(max_length=500_000)


class VersionOut(Out):
    id: int
    artifact_id: int
    version_number: int
    content: str
    created_by_agent_id: int | None
    created_at: datetime


class ArtifactOut(Out):
    id: int
    project_id: int
    task_id: int | None
    title: str
    kind: str
    state: str
    current_version_number: int | None
    created_at: datetime
    updated_at: datetime


class ArtifactDetail(ArtifactOut):
    content: str


TaskDetail.model_rebuild()
ArtifactStateResult.model_rebuild()


class ApprovalOut(Out):
    id: int
    project_id: int
    run_id: int | None
    description: str
    status: str
    requested_by_agent_id: int | None
    artifact_id: int | None
    created_at: datetime
    decided_at: datetime | None
    decided_by_email: str | None = None  # AD-59
    decided_via: str | None = None
    evaluation: EvaluationOut | None = None  # AD-160: the reviewer's verdict on the reply that asked
    action_type: str | None = None  # AD-161: the kind of step
    reason: str | None = None  # AD-161: why it needed approval


class ApprovalDecision(ApprovalOut):
    """The decided request, and the chat message that tells the agent (AD-27)."""

    follow_up_message_id: int | None = None


# AD-120: flows a project can run as @flow:name.
FLOW_NAME = r"^[a-z0-9][a-z0-9_-]{0,39}$"


class FlowInput(In):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    description: str = Field(default="", max_length=200)
    required: bool = True


class FlowCreate(In):
    name: str = Field(pattern=FLOW_NAME, description="Used as @flow:name in chat.")
    webhook_url: str = Field(min_length=8, max_length=2000)
    description: str = Field(default="", max_length=2000)
    inputs: list[FlowInput] = Field(default_factory=list, max_length=10)
    enabled: bool = True
    needs_approval: bool = Field(default=True, description="Pause each run until the owner approves (AD-76).")
    send_board: bool = Field(default=False, description="Send the task board with each call (AD-34).")

    @field_validator("inputs")
    @classmethod
    def _unique_inputs(cls, value: list[FlowInput]) -> list[FlowInput]:
        names = [i.name for i in value]
        if len(names) != len(set(names)):
            raise ValueError("input names must be unique")
        return value


class FlowUpdate(In):
    webhook_url: str | None = Field(default=None, min_length=8, max_length=2000)
    description: str | None = Field(default=None, max_length=2000)
    inputs: list[FlowInput] | None = Field(default=None, max_length=10)
    enabled: bool | None = None
    needs_approval: bool | None = None
    send_board: bool | None = None

    @field_validator("inputs")
    @classmethod
    def _unique_inputs(cls, value: list[FlowInput] | None) -> list[FlowInput] | None:
        return FlowCreate._unique_inputs(value) if value else value


class FlowStarter(In):
    webhook_url: str = Field(min_length=8, max_length=2000)


class FlowOut(Out):
    id: int
    project_id: int
    name: str
    handle: str
    webhook_url: str
    description: str
    inputs: list[FlowInput] = Field(validation_alias="input_list")
    enabled: bool
    needs_approval: bool
    send_board: bool = False
    runnable: bool = True
    problem: str = ""
    created_at: datetime


class BackupOut(BaseModel):
    name: str
    day: str
    size_bytes: int


class KeyStatus(BaseModel):
    status: Literal["set", "missing"]
    last4: str | None = None
    source: Literal["project", "default"] | None = None
    provider: str | None = None  # AD-158: which provider the project's agents run on


class ProjectSummary(BaseModel):
    project_id: int
    agents: int
    open_tasks: int
    approvals_waiting: int
    model: str
    key: KeyStatus


# --- V2 workspaces and invites (AD-36) ---------------------------------------------------------------

WorkspaceRole = Literal["owner", "admin", "member"]
InviteRole = Literal["admin", "member"]


class WorkspaceCreate(In):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceUpdate(In):
    name: str = Field(min_length=1, max_length=120)


class WorkspaceOut(BaseModel):
    id: int
    name: str
    role: WorkspaceRole
    current: bool


class MemberOut(BaseModel):
    user_id: int
    email: str
    role: WorkspaceRole


class MemberUpdate(In):
    role: WorkspaceRole


class CurrentWorkspace(BaseModel):
    id: int
    name: str
    role: WorkspaceRole
    members: list[MemberOut]
    permissions: list[str] = []


class InviteCreate(In):
    email: EmailStr
    role: InviteRole = "member"


class InviteCreated(Out):
    id: int
    email: str
    role: InviteRole
    expires_at: datetime
    # Shown once. Send it to the person; AgentDesk keeps only a hash.
    token: str


class InvitePreview(BaseModel):
    workspace_name: str
    email: str
    role: InviteRole
    status: Literal["valid", "expired", "accepted", "revoked"]


class InviteOut(Out):
    """An invite as the workspace's owners and admins see it (AD-116). The token is never shown again."""

    id: int
    email: str
    role: InviteRole
    status: Literal["valid", "expired", "accepted", "revoked"]
    created_at: datetime
    expires_at: datetime
    invited_by: str | None = None
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None


class InviteAccept(In):
    token: str = Field(min_length=10, max_length=200)


class WorkflowStepRunOut(Out):
    """One attempt at one step of a workflow run (AD-50)."""

    id: int
    position: int
    step_id: str
    step_type: str
    attempt: int
    status: str
    input: str
    output: str
    error: str
    agent_id: int | None
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    approval_id: int | None
    started_at: datetime
    finished_at: datetime | None


class WorkflowRunOut(Out):
    id: int
    project_id: int
    workflow_id: int | None
    workflow_name: str
    status: str
    test: bool
    inputs: dict[str, str]
    output: str
    error: str
    message_id: int | None
    started_by_user_id: int | None
    created_at: datetime
    finished_at: datetime | None

    @field_validator("inputs", mode="before")
    @classmethod
    def _inputs(cls, value):
        return json.loads(value or "{}") if isinstance(value, str) else value


class WorkflowRunDetail(WorkflowRunOut):
    steps: list[WorkflowStepRunOut]


class WorkflowRunPage(BaseModel):
    items: list[WorkflowRunOut]
    next_before_id: int | None


class WorkflowOut(Out):
    """A project's workflow (AD-117): its draft, what chat runs, and whether the two differ."""

    id: int
    project_id: int
    name: str
    handle: str
    description: str
    definition: dict
    published_definition: dict | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @field_validator("definition", "published_definition", mode="before")
    @classmethod
    def _parse(cls, value: object) -> object:
        return json.loads(value) if isinstance(value, str) else value

    @computed_field
    @property
    def has_unpublished_changes(self) -> bool:
        """True when the draft isn't what chat runs (never published counts)."""
        return self.published_definition != self.definition


class SlackStatus(Out):
    """AD-57: whether Slack can be connected here, and the connection if there is one."""

    configured: bool  # the server has the Slack app's credentials and a public address
    connected: bool
    status: Literal["active", "broken"] | None = None
    team_name: str = ""
    error: str = ""
    connected_at: datetime | None = None
    notify_channel_id: str | None = None  # AD-61
    notify_channel_name: str = ""
    can_manage: bool = False  # the caller may connect, change or disconnect it


class SlackInstallLink(Out):
    url: str


class SlackChannelOut(Out):
    """AD-58: a channel in the connected Slack workspace, and the project it's linked to, if any."""

    id: str
    name: str
    is_private: bool
    project_id: int | None = None


class SlackLinkOut(Out):
    project_id: int
    channel_id: str
    channel_name: str
    # False for a private channel AgentDesk hasn't been invited to; mentions there can't reach it yet.
    bot_in_channel: bool = True


class SlackNotifyOut(BaseModel):
    channel_id: str | None
    channel_name: str
    bot_in_channel: bool = True


class SlackChannelChoice(In):
    channel_id: str | None = Field(default=None, max_length=32, pattern=r"^[CG][A-Z0-9]+$")


class DiscordStatus(Out):
    """AD-156: whether Discord can be connected here, and the connected server if there is one."""

    configured: bool  # the server has the bot's details and a public address
    connected: bool
    status: Literal["active", "broken"] | None = None
    guild_id: str = ""
    guild_name: str = ""
    error: str = ""
    connected_at: datetime | None = None
    invite_url: str = ""  # Discord's page to add the bot to a server
    can_manage: bool = False


class DiscordServerOut(Out):
    """A Discord server the bot has been added to, and whether another AgentDesk workspace has it."""

    id: str
    name: str
    taken: bool = False


class DiscordServerChoice(In):
    guild_id: str = Field(min_length=1, max_length=32, pattern=r"^[0-9]+$")


class DiscordChannelOut(Out):
    id: str
    name: str
    project_id: int | None = None


class DiscordLinkOut(Out):
    project_id: int
    channel_id: str
    channel_name: str


class DiscordChannelChoice(In):
    channel_id: str | None = Field(default=None, max_length=32, pattern=r"^[0-9]+$")


class DiscordLinkCodeOut(BaseModel):
    """AD-157: the code a member types as /agentdesk link in Discord, and when it stops working."""

    code: str
    expires_at: datetime


class DiscordMeOut(BaseModel):
    """AD-157: whether the signed-in member's Discord account is linked."""

    linked: bool
    discord_username: str = ""
