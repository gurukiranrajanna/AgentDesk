import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { WorkflowRun, WorkflowRunDetail, WorkflowStepRun } from "@/lib/types";

function attempt(position: number, step_id: string, over: Partial<WorkflowStepRun> = {}): WorkflowStepRun {
  return {
    id: position * 10 + (over.attempt ?? 1), position, step_id, step_type: "agent", attempt: 1, status: "done", input: "",
    output: "", error: "", agent_id: 1, model: "", tokens_in: 0, tokens_out: 0, cost_usd: 0, approval_id: null,
    started_at: "2026-12-18T10:00:00Z", finished_at: "2026-12-18T10:00:01Z", ...over,
  };
}

function run(id: number, status: WorkflowRunDetail["status"], steps: WorkflowStepRun[], over: Partial<WorkflowRunDetail> = {}): WorkflowRunDetail {
  return {
    id, project_id: 1, workflow_id: 5, workflow_name: "blog", status, test: false, inputs: { topic: "tea" }, output: "", error: "",
    message_id: 3, started_by_user_id: 1, created_at: "2026-12-18T10:00:00Z", finished_at: "2026-12-18T10:00:05Z", steps, ...over,
  };
}

const failed = run(8, "failed", [attempt(0, "write", { output: "A post about tea" }), attempt(1, "post", { status: "failed", error: "The webhook answered 500." })], {
  error: "Step 2 (post) failed.",
});
const tested = run(7, "done", [attempt(0, "write"), attempt(1, "post", { output: "posted" })], { test: true, output: "posted", inputs: {} });
const row = (r: WorkflowRunDetail): WorkflowRun => Object.fromEntries(Object.entries(r).filter(([k]) => k !== "steps")) as WorkflowRun;
const failedRow = row(failed);
const testedRow = row(tested);

function open(routes = {}) {
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [],
    "GET /api/projects/1/flows": [],
    "GET /api/workflows/5": workflow(),
    "GET /api/projects/1/workflow-runs?workflow_id=5": { items: [failedRow, testedRow], next_before_id: 7 },
    "GET /api/projects/1/workflow-runs?workflow_id=5&before_id=7": { items: [{ ...testedRow, id: 6, test: false }], next_before_id: null },
    "GET /api/workflow-runs/8": failed,
    "GET /api/workflow-runs/7": tested,
    "GET /api/workflow-runs/6": { ...tested, id: 6, test: false },
    ...routes,
  });
  renderApp("/projects/1/workflows/5/runs");
  return api;
}

describe("workflow run history (AD-113)", () => {
  it("lists runs newest first and shows the latest run's steps", async () => {
    open();
    const runs = await screen.findByRole("list", { name: "Runs" });
    expect(within(runs).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Run 8, Failed", "Run 7, Finished, test"]);
    const detail = await screen.findByRole("region", { name: "Run 8" });
    expect(within(detail).getByText("Step 2 (post) failed.")).toBeInTheDocument();
    expect(within(detail).getByRole("listitem", { name: "write" })).toHaveTextContent("A post about tea");
    expect(within(detail).getByRole("listitem", { name: "post" })).toHaveTextContent("The webhook answered 500.");
    expect(within(detail).getByText("topic")).toBeInTheDocument();
    expect(within(detail).getByText("tea")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(within(runs).getByRole("button", { name: "Run 7, Finished, test" }));
    const other = await screen.findByRole("region", { name: "Run 7" });
    expect(within(other).getByText("Final output")).toBeInTheDocument();
    expect(within(other).queryByRole("button", { name: "Retry from this step" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show older runs" }));
    expect(await within(runs).findByRole("button", { name: "Run 6, Finished" })).toBeInTheDocument();
  });

  it("retries a failed step from this view", async () => {
    let retried = false;
    const api = open({
      "GET /api/workflow-runs/8": () => (retried ? run(8, "done", [...failed.steps, attempt(1, "post", { attempt: 2, output: "posted" })], { output: "posted" }) : failed),
      "POST /api/workflow-runs/8/retry": () => {
        retried = true;
        return { ...failedRow, status: "running", error: "" };
      },
    });
    const user = userEvent.setup();
    const detail = await screen.findByRole("region", { name: "Run 8" });
    await user.click(within(detail).getByRole("button", { name: "Retry from this step" }));
    expect(api.calls.some((c) => c.method === "POST" && c.path === "/api/workflow-runs/8/retry")).toBe(true);
    const post = await within(detail).findByRole("listitem", { name: "post" });
    expect(await within(post).findByText("try 2")).toBeInTheDocument();
    expect(post).toHaveTextContent("posted");
    expect(within(detail).queryByRole("button", { name: "Retry from this step" })).not.toBeInTheDocument();
  });

  it("says when a retry is refused", async () => {
    open({ "POST /api/workflow-runs/8/retry": apiError(409, "This run is already running.") });
    const user = userEvent.setup();
    const detail = await screen.findByRole("region", { name: "Run 8" });
    await user.click(within(detail).getByRole("button", { name: "Retry from this step" }));
    expect(await within(detail).findByRole("alert")).toHaveTextContent("This run is already running.");
  });

  it("has a way in from the builder, and says when there are no runs", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [],
      "GET /api/projects/1/flows": [],
      "GET /api/projects/1/workflows": [workflow()],
      "GET /api/workflows/5": workflow(),
      "GET /api/projects/1/workflow-runs?workflow_id=5": { items: [], next_before_id: null },
    });
    renderApp("/projects/1/workflows/5");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Run history" }));
    expect(await screen.findByText("No runs yet")).toBeInTheDocument();
  });
});
