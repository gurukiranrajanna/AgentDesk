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
}

export interface Agent {
  id: number;
  project_id: number;
  name: string;
  handle: string;
  colour: string;
  system_prompt: string;
  created_at: string;
}

export interface LlmKey {
  id: number;
  provider: string;
  last4: string;
  is_default: boolean;
  created_at: string;
}

export interface KeyTestResult {
  ok: boolean;
  model: string | null;
  error: { code: string; message: string } | null;
}

export type SenderType = "user" | "agent" | "system";

export interface Message {
  id: number;
  project_id: number;
  sender_type: SenderType;
  agent_id: number | null;
  content: string;
  created_at: string;
  task_id: number | null;
  approval_id: number | null;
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
  key: { status: "set" | "missing"; last4: string | null; source: "project" | "default" | null };
}
