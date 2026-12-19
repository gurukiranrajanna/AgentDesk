import type * as T from "@/lib/types";

const at = "2026-12-12T09:00:00";

export const project = (over: Partial<T.Project> = {}): T.Project => ({
  id: 1, name: "Shop app", description: "", llm_key_id: null, created_at: at, ...over,
});

export const agent = (over: Partial<T.Agent> = {}): T.Agent => ({
  id: 1, project_id: 1, name: "Product manager", handle: "pm", colour: "#DDE8FB", system_prompt: "", created_at: at, ...over,
});

export const message = (over: Partial<T.Message> = {}): T.Message => ({
  id: 1, project_id: 1, sender_type: "user", agent_id: null, content: "hello", created_at: at, task_id: null,
  approval_id: null, ...over,
});

export const run = (over: Partial<T.Run> = {}): T.Run => ({
  id: 1, message_id: 1, reply_message_id: 2, agent_id: 1, kind: "agent", depth: 0, status: "done", input: "",
  output: "", error: "", started_at: at, finished_at: at, model: "stub", tokens_in: 10, tokens_out: 20, cost_usd: 0,
  task_id: null, flow_id: null, ...over,
});

export const task = (over: Partial<T.Task> = {}): T.Task => ({
  id: 1, project_id: 1, title: "Write the spec", description: "", status: "todo", owner_agent_id: null,
  created_at: at, updated_at: at, ...over,
});

export const artifact = (over: Partial<T.ArtifactDetail> = {}): T.ArtifactDetail => ({
  id: 1, project_id: 1, task_id: null, title: "Spec", kind: "doc", state: "draft", current_version_number: 1,
  created_at: at, updated_at: at, content: "# Spec", ...over,
});

export const approval = (over: Partial<T.Approval> = {}): T.Approval => ({
  id: 1, project_id: 1, run_id: null, description: "Approve doc \"Spec\"", status: "pending",
  requested_by_agent_id: null, artifact_id: null, created_at: at, decided_at: null, ...over,
});

export const flow = (over: Partial<T.Flow> = {}): T.Flow => ({
  id: 1, project_id: 1, name: "create-issue", handle: "@flow:create-issue", webhook_url: "https://n8n.example.com/webhook/x",
  description: "Open a GitHub issue", inputs: [{ name: "title", description: "", required: true }], enabled: true,
  needs_approval: true, send_board: false, runnable: true, problem: "", created_at: at, ...over,
});

export const workflow = (over: Partial<T.Workflow> = {}): T.Workflow => ({
  id: 5, project_id: 1, name: "digest", handle: "@flow:digest", description: "", definition: { inputs: [], steps: [] },
  published_definition: null, published_at: null, has_unpublished_changes: true, created_at: at, updated_at: at, ...over,
});
