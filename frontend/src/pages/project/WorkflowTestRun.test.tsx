import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { WorkflowDefinition, WorkflowRunDetail, WorkflowStepRun } from "@/lib/types";

const definition: WorkflowDefinition = {
  inputs: [
    { name: "topic", description: "What to write about", required: true },
    { name: "tone", description: "", required: false },
  ],
  steps: [
    { id: "write", name: "Draft the post", type: "agent", agent: "writer", prompt: "Write about {{inputs.topic}}" },
    { id: "post", type: "webhook", url: "https://hooks.example.com/x", body: "{{previous}}" },
  ],
};

function attempt(position: number, step_id: string, over: Partial<WorkflowStepRun> = {}): WorkflowStepRun {
  return {
    id: position * 10 + (over.attempt ?? 1), position, step_id, step_type: position === 0 ? "agent" : "webhook", attempt: 1,
    status: "done", input: "", output: "", error: "", agent_id: null, model: "", tokens_in: 0, tokens_out: 0, cost_usd: 0,
    approval_id: null, started_at: "2026-12-18T10:00:00Z", finished_at: "2026-12-18T10:00:01Z", ...over,
  };
}

function runOf(status: WorkflowRunDetail["status"], steps: WorkflowStepRun[], over: Partial<WorkflowRunDetail> = {}): WorkflowRunDetail {
  return {
    id: 9, project_id: 1, workflow_id: 5, workflow_name: "blog", status, test: true, inputs: {}, output: "", error: "",
    message_id: null, started_by_user_id: 1, created_at: "2026-12-18T10:00:00Z", finished_at: null, steps, ...over,
  };
}

function open(testRun: (body: { inputs: Record<string, string> }) => unknown, more = {}) {
  const w = workflow({ definition });
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ handle: "writer", name: "Writer" })],
    "GET /api/projects/1/flows": [],
    "GET /api/projects/1/workflows": [w],
    "GET /api/workflows/5": w,
    "PATCH /api/workflows/5": (body: object) => ({ ...w, ...body }),
    "POST /api/workflows/5/test-run": testRun,
    ...more,
  });
  renderApp("/projects/1/workflows/5");
  return api;
}

describe("test run from the builder (AD-55)", () => {
  it("runs the draft with sample inputs and highlights the failing step", async () => {
    const failed = runOf(
      "failed",
      [
        attempt(0, "write", { output: "Tea is lovely." }),
        attempt(1, "post", { status: "failed", error: "The webhook answered 500." }),
        attempt(1, "post", { attempt: 2, status: "failed", error: "The webhook answered 502." }),
      ],
      { error: "Step 2 (post) failed." },
    );
    const api = open(() => failed);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Test run" }));
    const panel = screen.getByRole("complementary", { name: "Test run" });
    const run = within(panel).getByRole("button", { name: "Run test" });
    expect(run).toBeDisabled();
    await user.type(within(panel).getByLabelText("topic"), " tea ");
    await user.click(run);

    const steps = await within(panel).findByRole("list", { name: "Step results" });
    expect(api.calls.find((c) => c.path === "/api/workflows/5/test-run")?.body).toEqual({ inputs: { topic: "tea" } });
    expect(within(steps).getByRole("listitem", { name: "Draft the post" })).toHaveTextContent("Tea is lovely.");
    const post = within(steps).getByRole("listitem", { name: "post" });
    expect(post).toHaveTextContent("The webhook answered 502.");
    expect(post).toHaveTextContent("try 2");
    expect(post).not.toHaveTextContent("500");
    expect(within(panel).getByText("Step 2 (post) failed.")).toBeInTheDocument();

    expect(screen.getByRole("group", { name: "Webhook step post" })).toHaveAttribute("data-mark", "failed");
    expect(screen.getByRole("group", { name: "Agent step Draft the post" })).toHaveAttribute("data-mark", "done");
    await user.click(within(panel).getByRole("button", { name: "Close test run" }));
    expect(screen.getByRole("group", { name: "Webhook step post" })).not.toHaveAttribute("data-mark");
  });

  it("saves unsaved changes before running", async () => {
    const api = open(() => runOf("done", [attempt(0, "write"), attempt(1, "post")], { output: "ok", finished_at: "2026-12-18T10:00:02Z" }));
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add approval step" }));
    await user.click(screen.getByRole("button", { name: "Test run" }));
    await user.type(screen.getByLabelText("topic"), "tea");
    await user.click(screen.getByRole("button", { name: "Run test" }));
    expect(await screen.findByText("Final output")).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method !== "GET").map((c) => c.path)).toEqual(["/api/workflows/5", "/api/workflows/5/test-run"]);
    expect(screen.getByText("All changes saved")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Delete step approval_1" }));
    expect(screen.getByText("You've changed the workflow since this test ran.")).toBeInTheDocument();
  });

  it("follows a run that waits for an approval until it finishes", async () => {
    let reads = 0;
    open(() => runOf("waiting", [attempt(0, "write", { step_type: "approval", status: "waiting" })]), {
      "GET /api/workflow-runs/9": () => (++reads, runOf("done", [attempt(0, "write"), attempt(1, "post")])),
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Test run" }));
    await user.type(screen.getByLabelText("topic"), "tea");
    await user.click(screen.getByRole("button", { name: "Run test" }));
    const panel = await screen.findByRole("complementary", { name: "Test run" });
    expect(await within(panel).findByRole("link", { name: "Approvals" })).toHaveAttribute("href", "/approvals");
    expect(await screen.findByText("Finished", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(reads).toBeGreaterThan(0);
  }, 10000);

  it("shows why a test couldn't start", async () => {
    open(() => apiError(422, "topic is required.", [{ field: "inputs", message: "topic is required." }]));
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Test run" }));
    await user.type(screen.getByLabelText("topic"), "x");
    await user.click(screen.getByRole("button", { name: "Run test" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("topic is required.");
  });
});
