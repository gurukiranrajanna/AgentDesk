import type * as T from "./types";

/** One problem with one field, as the API reports it in error.details. */
export interface FieldProblem {
  field?: string;
  message: string;
}

/** Any non-2xx answer. The API always sends {error: {code, message, details}}. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: FieldProblem[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** The message for one field, if the API named it. */
  fieldMessage(field: string): string | undefined {
    return this.details.find((d) => d.field === field || d.field?.endsWith(`.${field}`))?.message;
  }
}

export const CSRF_COOKIE = "agentdesk_csrf";

export function csrfToken(): string {
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${CSRF_COOKIE}=`));
  return match ? decodeURIComponent(match.slice(CSRF_COOKIE.length + 1)) : "";
}

type Listener = () => void;
const signedOutListeners = new Set<Listener>();

/** Called when the API answers 401, so the app can go back to the login page. */
export function onSignedOut(listener: Listener): () => void {
  signedOutListeners.add(listener);
  return () => signedOutListeners.delete(listener);
}

async function request<R>(method: string, path: string, body?: unknown): Promise<R> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken();
  const res = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as R;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error;
    if (res.status === 401 && !path.startsWith("/api/auth/")) signedOutListeners.forEach((l) => l());
    throw new ApiError(res.status, err?.code ?? "error", err?.message ?? `Request failed (${res.status}).`, err?.details ?? []);
  }
  return data as R;
}

const get = <R>(path: string) => request<R>("GET", path);
const post = <R>(path: string, body?: unknown) => request<R>("POST", path, body ?? {});
const patch = <R>(path: string, body: unknown) => request<R>("PATCH", path, body);
const put = <R>(path: string, body: unknown) => request<R>("PUT", path, body);
const del = (path: string) => request<void>("DELETE", path);

function query(params: Record<string, string | number | undefined | null>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null) q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

const p = (pid: number) => `/api/projects/${pid}`;

export const api = {
  auth: {
    status: () => get<T.AuthStatus>("/api/auth/status"),
    setup: (email: string, password: string) => post<T.Me>("/api/auth/setup", { email, password }),
    login: (email: string, password: string) => post<T.Me>("/api/auth/login", { email, password }),
    signup: (email: string, password: string, inviteToken?: string) =>
      post<T.Me>("/api/auth/signup", { email, password, invite_token: inviteToken ?? null }),
    logout: () => post<void>("/api/auth/logout"),
    me: () => get<T.Me>("/api/auth/me"),
  },
  slack: {
    status: () => get<T.SlackStatus>("/api/slack"),
    install: () => post<{ url: string }>("/api/slack/install"),
    disconnect: () => del("/api/slack"),
    channels: () => get<T.SlackChannel[]>("/api/slack/channels"),
    links: () => get<T.SlackLink[]>("/api/slack/links"),
    link: (pid: number, channelId: string | null) =>
      put<T.SlackLink | null>(`${p(pid)}/slack-channel`, { channel_id: channelId }),
    setNotify: (channelId: string | null) =>
      put<T.SlackNotify>("/api/slack/notify-channel", { channel_id: channelId }),
  },
  discord: {
    status: () => get<T.DiscordStatus>("/api/discord"),
    servers: () => get<T.DiscordServer[]>("/api/discord/servers"),
    connect: (guildId: string) => put<T.DiscordStatus>("/api/discord/server", { guild_id: guildId }),
    disconnect: () => del("/api/discord"),
    channels: () => get<T.DiscordChannel[]>("/api/discord/channels"),
    link: (pid: number, channelId: string | null) =>
      put<T.DiscordLink | null>(`${p(pid)}/discord-channel`, { channel_id: channelId }),
    me: () => get<T.DiscordMe>("/api/discord/me"),
    linkCode: () => post<T.DiscordLinkCode>("/api/discord/link-code"),
    unlinkMe: () => del("/api/discord/me"),
  },
  workspace: {
    current: () => get<T.CurrentWorkspace>("/api/workspace"),
    rename: (name: string) => patch<T.CurrentWorkspace>("/api/workspace", { name }),
    setRole: (userId: number, role: T.WorkspaceRole) =>
      patch<T.CurrentWorkspace>(`/api/workspace/members/${userId}`, { role }),
    removeMember: (userId: number) => del(`/api/workspace/members/${userId}`),
    invites: () => get<T.Invite[]>("/api/workspace/invites"),
    invite: (email: string, role: T.InviteRole) => post<T.InviteCreated>("/api/workspace/invites", { email, role }),
    revokeInvite: (id: number) => request<T.Invite>("DELETE", `/api/workspace/invites/${id}`),
  },
  invites: {
    preview: (token: string) => get<T.InvitePreview>(`/api/invites/${encodeURIComponent(token)}`),
    accept: (token: string) => post<T.Workspace>("/api/invites/accept", { token }),
  },
  projects: {
    list: () => get<T.Project[]>("/api/projects"),
    get: (pid: number) => get<T.Project>(p(pid)),
    create: (body: { name: string; description?: string }) => post<T.Project>("/api/projects", body),
    update: (pid: number, body: Partial<Pick<T.Project, "name" | "description" | "llm_key_id" | "evaluator_agent_id">>) =>
      patch<T.Project>(p(pid), body),
    remove: (pid: number) => del(p(pid)),
    summary: (pid: number) => get<T.ProjectSummary>(`${p(pid)}/summary`),
  },
  directory: {
    agents: (q = "", limit = 200) => get<T.DirectoryAgent[]>(`/api/agents${query({ q: q || undefined, limit })}`),
  },
  audit: {
    summons: (filters: T.SummonFilters, beforeId?: number | null) =>
      get<T.SummonPage>(`/api/audit/summons${query({ ...filters, before_id: beforeId })}`),
  },
  agents: {
    list: (pid: number) => get<T.Agent[]>(`${p(pid)}/agents`),
    create: (pid: number, body: Pick<T.Agent, "name" | "handle" | "colour" | "system_prompt">) =>
      post<T.Agent>(`${p(pid)}/agents`, body),
    update: (pid: number, id: number, body: Partial<Pick<T.Agent, "name" | "handle" | "colour" | "system_prompt">>) =>
      patch<T.Agent>(`${p(pid)}/agents/${id}`, body),
    remove: (pid: number, id: number) => del(`${p(pid)}/agents/${id}`),
    starter: (pid: number, template = "software-team") => post<T.Agent[]>(`${p(pid)}/agents/starter/${template}`),
  },
  keys: {
    list: () => get<T.LlmKey[]>("/api/keys"),
    providers: () => get<T.LlmProvider[]>("/api/keys/providers"),
    create: (body: T.NewKey) => post<T.LlmKey>("/api/keys", body),
    changeModel: (id: number, model: string) => patch<T.LlmKey>(`/api/keys/${id}`, { model }),
    makeDefault: (id: number) => post<T.LlmKey>(`/api/keys/${id}/default`),
    test: (id: number) => post<T.KeyTestResult>(`/api/keys/${id}/test`),
    remove: (id: number) => del(`/api/keys/${id}`),
  },
  messages: {
    list: (pid: number, before?: number, limit = 50) =>
      get<T.MessagePage>(`${p(pid)}/messages${query({ before, limit })}`),
    send: (pid: number, content: string, taskId?: number, slackThreadId?: number) =>
      post<T.Message>(`${p(pid)}/messages`, {
        content,
        task_id: taskId ?? null,
        ...(slackThreadId ? { slack_thread_id: slackThreadId } : {}),
      }),
    streamUrl: (pid: number, messageId: number) => `${p(pid)}/messages/${messageId}/stream`,
  },
  runs: {
    list: (pid: number, messageId?: number) => get<T.Run[]>(`${p(pid)}/runs${query({ message_id: messageId })}`),
    get: (pid: number, id: number) => get<T.Run>(`${p(pid)}/runs/${id}`),
  },
  settings: {
    get: () => get<T.Settings>("/api/settings"),
    update: (body: Partial<Pick<T.Settings, "daily_spend_cap_usd" | "timezone">>) =>
      patch<T.Settings>("/api/settings", body),
  },
  tasks: {
    list: (pid: number) => get<T.Task[]>(`${p(pid)}/tasks`),
    get: (pid: number, id: number) => get<T.TaskDetail>(`${p(pid)}/tasks/${id}`),
    create: (pid: number, body: { title: string; description?: string; status?: T.TaskStatus }) =>
      post<T.Task>(`${p(pid)}/tasks`, body),
    update: (
      pid: number,
      id: number,
      body: Partial<Pick<T.Task, "title" | "description" | "status" | "owner_agent_id">>,
    ) => patch<T.Task>(`${p(pid)}/tasks/${id}`, body),
  },
  artifacts: {
    list: (pid: number, filter: { task_id?: number; state?: T.ArtifactState } = {}) =>
      get<T.Artifact[]>(`${p(pid)}/artifacts${query(filter)}`),
    get: (pid: number, id: number) => get<T.ArtifactDetail>(`${p(pid)}/artifacts/${id}`),
    create: (pid: number, body: { title: string; kind?: "doc" | "code"; content?: string; task_id?: number }) =>
      post<T.ArtifactDetail>(`${p(pid)}/artifacts`, body),
    versions: (pid: number, id: number) => get<T.ArtifactVersion[]>(`${p(pid)}/artifacts/${id}/versions`),
    saveVersion: (pid: number, id: number, content: string) =>
      post<T.ArtifactVersion>(`${p(pid)}/artifacts/${id}/versions`, { content }),
    setState: (pid: number, id: number, state: T.ArtifactState) =>
      post<T.ArtifactStateResult>(`${p(pid)}/artifacts/${id}/state`, { state }),
  },
  approvals: {
    all: (status?: T.ApprovalStatus) => get<T.Approval[]>(`/api/approvals${query({ status })}`),
    list: (pid: number, status?: T.ApprovalStatus) =>
      get<T.Approval[]>(`${p(pid)}/approvals${query({ status })}`),
    approve: (id: number) => post<T.Approval>(`/api/approvals/${id}/approve`),
    reject: (id: number) => post<T.Approval>(`/api/approvals/${id}/reject`),
  },
  workflows: {
    list: (pid: number) => get<T.Workflow[]>(`${p(pid)}/workflows`),
    get: (id: number) => get<T.Workflow>(`/api/workflows/${id}`),
    create: (pid: number, body: { name: string; description?: string; definition?: T.WorkflowDefinition }) =>
      post<T.Workflow>(`${p(pid)}/workflows`, body),
    update: (id: number, body: Partial<Pick<T.Workflow, "name" | "description" | "definition">>) =>
      patch<T.Workflow>(`/api/workflows/${id}`, body),
    remove: (id: number) => del(`/api/workflows/${id}`),
    publish: (id: number) => post<T.Workflow>(`/api/workflows/${id}/publish`),
    testRun: (id: number, inputs: Record<string, string>) => post<T.WorkflowRunDetail>(`/api/workflows/${id}/test-run`, { inputs }),
  },
  workflowRuns: {
    list: (pid: number, params: { workflow_id?: number; before_id?: number } = {}) =>
      get<T.WorkflowRunPage>(`${p(pid)}/workflow-runs${query({ workflow_id: params.workflow_id?.toString(), before_id: params.before_id?.toString() })}`),
    get: (id: number) => get<T.WorkflowRunDetail>(`/api/workflow-runs/${id}`),
    retry: (id: number) => post<T.WorkflowRun>(`/api/workflow-runs/${id}/retry`),
  },
  flows: {
    list: (pid: number, includeUnavailable = false) =>
      get<T.Flow[]>(`${p(pid)}/flows${query({ include_unavailable: includeUnavailable ? "true" : undefined })}`),
  },
};
