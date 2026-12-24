// Shapes the AgentDesk API returns. They mirror backend/app/schemas.py.

export interface Me {
  id: number;
  email: string;
}

export interface AuthStatus {
  setup_needed: boolean;
  signed_in: boolean;
  /** "open" lets anyone make an account; "invite" needs an invite link (AD-109). */
  signup?: "invite" | "open";
}

export type WorkspaceRole = "owner" | "admin" | "member";
export type InviteRole = "admin" | "member";
export type InviteStatus = "valid" | "expired" | "accepted" | "revoked";

export interface Workspace {
  id: number;
  name: string;
  role: WorkspaceRole;
  current: boolean;
}

export interface Member {
  user_id: number;
  email: string;
  role: WorkspaceRole;
}

/** The workspace you're working in, with its members and what your role lets you do (AD-110). */
export interface CurrentWorkspace {
  id: number;
  name: string;
  role: WorkspaceRole;
  members: Member[];
  permissions: string[];
}

/** An invite as owners and admins see it. The token is only in InviteCreated, once. */
export interface Invite {
  id: number;
  email: string;
  role: InviteRole;
  status: InviteStatus;
  created_at: string;
  expires_at: string;
  invited_by: string | null;
  accepted_at: string | null;
  revoked_at: string | null;
}

export interface InviteCreated {
  id: number;
  email: string;
  role: InviteRole;
  expires_at: string;
  token: string;
}

/** What an invite link is for, shown before anyone signs in (AD-109). */
export interface InvitePreview {
  workspace_name: string;
  email: string;
  role: InviteRole;
  status: InviteStatus;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  llm_key_id: number | null;
  created_at: string;
  evaluator_agent_id?: number | null; // AD-160: the agent that reviews replies; null means off
}

export interface Agent {
  id: number;
  project_id: number;
  name: string;
  handle: string;
  colour: string;
  system_prompt: string;
  /** AD-159: the agent's own key; null means the project's key. */
  llm_key_id?: number | null;
  /** AD-159: the model to run on the agent's own key; null means that key's model. */
  model?: string | null;
  /** AD-159: what the agent runs on now. Null when no key is set up yet. */
  runs_on?: RunsOn | null;
  created_at: string;
}

/** The provider and model an agent runs on right now, and whether its runs cost money (AD-159). */
export interface RunsOn {
  provider: string;
  provider_name: string;
  model: string;
  paid: boolean;
  /** "agent" when the agent has its own key, "project" when it uses the project's. */
  source: "agent" | "project";
}

/** What the agent editor sends. */
export type AgentDraft = Pick<Agent, "name" | "handle" | "colour" | "system_prompt" | "llm_key_id" | "model">;

export interface LlmKey {
  id: number;
  provider: string;
  /** AD-158: the model this key runs, the owner's choice or the provider's default. */
  model: string;
  /** Ollama's server address; null for providers on the internet. */
  base_url: string | null;
  last4: string;
  is_default: boolean;
  created_at: string;
}

/** One provider the Add a key form offers (AD-158). */
export interface LlmProvider {
  id: string;
  name: string;
  default_model: string;
  needs_key: boolean;
  takes_base_url: boolean;
  default_base_url: string;
  /** False for Ollama on a hosted server, which can't reach the owner's computer. */
  available: boolean;
  /** AD-159: runs cost nothing (Ollama on the owner's own computer). */
  free?: boolean;
}

export interface NewKey {
  provider: string;
  api_key?: string;
  model?: string;
  base_url?: string;
  is_default: boolean;
}

export interface KeyTestResult {
  ok: boolean;
  model: string | null;
  error: { code: string; message: string } | null;
}

export type SenderType = "user" | "agent" | "system";

/** A reviewer agent's verdict on an agent reply (AD-160). */
export interface Evaluation {
  verdict: "pass" | "concern" | "unclear" | "error";
  reasoning: string;
  evaluator_agent_id: number | null;
  model: string;
}

export interface Message {
  id: number;
  project_id: number;
  sender_type: SenderType;
  agent_id: number | null;
  content: string;
  created_at: string;
  task_id: number | null;
  approval_id: number | null;
  slack_thread_id?: number | null; // AD-60: part of a Slack thread
  evaluation?: Evaluation | null; // AD-160
}

export interface MessagePage {
  items: Message[];
  next_cursor: number | null;
}

export interface Run {
  id: number;
  message_id: number;
  reply_message_id: number | null;
  agent_id: number | null;
  kind: string;
  depth: number;
  status: string;
  input: string;
  output: string;
  error: string;
  started_at: string | null;
  finished_at: string | null;
  model: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  task_id: number | null;
  flow_id: number | null;
}

export interface Settings {
  daily_spend_cap_usd: number | null;
  timezone: string;
  spend_today_usd: number;
}

export type TaskStatus = "todo" | "in_progress" | "in_review" | "done";

export interface Task {
  id: number;
  project_id: number;
  title: string;
  description: string;
  status: TaskStatus;
  owner_agent_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface TaskDetail extends Task {
  runs: Run[];
  artifacts: Artifact[];
}

export type ArtifactState = "draft" | "reviewed" | "approved";

export interface Artifact {
  id: number;
  project_id: number;
  task_id: number | null;
  title: string;
  kind: "doc" | "code";
  state: ArtifactState;
  current_version_number: number | null;
  created_at: string;
  updated_at: string;
}

export interface ArtifactDetail extends Artifact {
  content: string;
}

export interface ArtifactVersion {
  id: number;
  artifact_id: number;
  version_number: number;
  content: string;
  created_by_agent_id: number | null;
  created_at: string;
}

export interface ArtifactStateResult {
  artifact: ArtifactDetail;
  approval_id: number | null;
}

export type ApprovalStatus = "pending" | "approved" | "rejected";

export interface Approval {
  id: number;
  project_id: number;
  run_id: number | null;
  description: string;
  status: ApprovalStatus;
  requested_by_agent_id: number | null;
  artifact_id: number | null;
  created_at: string;
  decided_at: string | null;
  decided_by_email?: string | null; // AD-59
  decided_via?: "web" | "slack" | null;
  evaluation?: Evaluation | null; // AD-160: the reviewer's verdict on the reply that asked
  action_type?: string | null; // AD-161: the kind of step
  reason?: string | null; // AD-161: why it needed approval
}

export interface FlowInput {
  name: string;
  description: string;
  required: boolean;
}

export interface Flow {
  id: number;
  project_id: number;
  name: string;
  handle: string;
  webhook_url: string;
  description: string;
  inputs: FlowInput[];
  enabled: boolean;
  needs_approval: boolean;
  send_board: boolean;
  runnable: boolean;
  problem: string;
  created_at: string;
}

export interface ProjectSummary {
  project_id: number;
  agents: number;
  open_tasks: number;
  approvals_waiting: number;
  model: string;
  key: { status: "set" | "missing"; last4: string | null; source: "project" | "default" | null; provider: string | null };
}

/** An agent anywhere in the workspace, with the @ that reaches it from another project (AD-41). */
export interface DirectoryAgent {
  id: number;
  name: string;
  handle: string;
  colour: string;
  project_id: number;
  project_name: string;
  mention: string;
}

export type SummonOutcome = "ran" | "refused";

/** One agent summoned across projects, run or refused (AD-44). */
export interface Summon {
  id: number;
  created_at: string;
  outcome: SummonOutcome;
  reason: string;
  source_project_id: number | null;
  source_project_name: string;
  target_project_id: number | null;
  target_project_name: string;
  agent_id: number | null;
  agent_mention: string;
  by_user: string | null;
  by_agent: string;
  message_id: number | null;
  run_id: number | null;
}

/** A page of the workspace summon log, newest first (AD-118). */
export interface SummonPage {
  items: Summon[];
  next_before_id: number | null;
  timezone: string;
}

export interface SummonFilters {
  project_id?: number;
  agent_id?: number;
  outcome?: SummonOutcome;
  from?: string;
  to?: string;
}

/** A workflow step as the builder edits it (AD-47). */
export type WorkflowStep =
  | { id: string; name?: string; type: "agent"; agent: string; prompt: string; retries?: number }
  | { id: string; name?: string; type: "webhook"; url: string; body?: string; retries?: number }
  | { id: string; name?: string; type: "approval"; message: string };

export type WorkflowStepType = WorkflowStep["type"];

/** Where the builder draws each step and the arrows between them (AD-52). */
export interface WorkflowLayout {
  positions: Record<string, { x: number; y: number }>;
  edges: [string, string][];
}

export interface WorkflowDefinition {
  inputs: FlowInput[];
  steps: WorkflowStep[];
  layout?: WorkflowLayout;
}

/** A project's own workflow (AD-117): the draft, what chat runs, and whether they differ. */
export interface Workflow {
  id: number;
  project_id: number;
  name: string;
  handle: string;
  description: string;
  definition: WorkflowDefinition;
  published_definition: WorkflowDefinition | null;
  published_at: string | null;
  has_unpublished_changes: boolean;
  created_at: string;
  updated_at: string;
}

export type WorkflowRunStatus = "running" | "waiting" | "done" | "failed";

/** One attempt at one step of a workflow run (AD-50). */
export interface WorkflowStepRun {
  id: number;
  position: number;
  step_id: string;
  step_type: WorkflowStepType;
  attempt: number;
  status: "running" | "waiting" | "done" | "failed";
  input: string;
  output: string;
  error: string;
  agent_id: number | null;
  model: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  approval_id: number | null;
  started_at: string;
  finished_at: string | null;
}

export interface WorkflowRun {
  id: number;
  project_id: number;
  workflow_id: number | null;
  workflow_name: string;
  status: WorkflowRunStatus;
  test: boolean;
  inputs: Record<string, string>;
  output: string;
  error: string;
  message_id: number | null;
  started_by_user_id: number | null;
  created_at: string;
  finished_at: string | null;
}

export interface WorkflowRunDetail extends WorkflowRun {
  steps: WorkflowStepRun[];
}

export interface WorkflowRunPage {
  items: WorkflowRun[];
  next_before_id: number | null;
}

/** AD-57: the workspace's Slack connection. */
export interface SlackStatus {
  configured: boolean;
  connected: boolean;
  status: "active" | "broken" | null;
  team_name: string;
  error: string;
  connected_at: string | null;
  can_manage: boolean;
  /** AD-61: where new approvals and finished workflow runs are posted, if anywhere. */
  notify_channel_id: string | null;
  notify_channel_name: string;
}

export interface SlackNotify {
  channel_id: string | null;
  channel_name: string;
  bot_in_channel: boolean;
}

/** A Slack channel AgentDesk can see, and the project it is linked to (AD-58). */
export interface SlackChannel {
  id: string;
  name: string;
  is_private: boolean;
  project_id: number | null;
}

export interface SlackLink {
  project_id: number;
  channel_id: string;
  channel_name: string;
  bot_in_channel: boolean;
}

/** AD-156: the workspace's Discord server, connected in place of WhatsApp. */
export interface DiscordStatus {
  configured: boolean;
  connected: boolean;
  status: "active" | "broken" | null;
  guild_id: string;
  guild_name: string;
  error: string;
  connected_at: string | null;
  /** Discord's page to add the bot to a server. Empty until Discord is set up on the server. */
  invite_url: string;
  can_manage: boolean;
}

/** A Discord server the bot is in; taken means another AgentDesk workspace has it. */
export interface DiscordServer {
  id: string;
  name: string;
  taken: boolean;
}

export interface DiscordChannel {
  id: string;
  name: string;
  project_id: number | null;
}

export interface DiscordLink {
  project_id: number;
  channel_id: string;
  channel_name: string;
}

/** AD-157: the code a member types as /agentdesk link in Discord. */
export interface DiscordLinkCode {
  code: string;
  expires_at: string;
}

export interface DiscordMe {
  linked: boolean;
  discord_username: string;
}
