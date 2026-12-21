import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { approval, project, task } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Approval, ProjectSummary, Task } from "@/lib/types";

function setup() {
  let tasks: Task[] = [task({ id: 1, title: "Write the spec" }), task({ id: 2, title: "Build it", status: "in_progress" })];
  let approvals: Approval[] = [approval({ id: 5, description: "Send the newsletter" })];
  const summary = (): ProjectSummary => ({
    project_id: 1,
    agents: 5,
    open_tasks: tasks.filter((t) => t.status !== "done").length,
    approvals_waiting: approvals.filter((a) => a.status === "pending").length,
    model: "claude-opus-5-5",
    key: { status: "set", last4: "wxyz", source: "default", provider: "anthropic" },
  });
  return fakeApi({
    ...signedIn,
    "GET /api/projects": [project()],
    "GET /api/projects/1": project(),
    "GET /api/projects/1/summary": summary,
    "GET /api/projects/1/agents": [],
    "GET /api/projects/1/flows": [],
    "GET /api/projects/1/artifacts": [],
    "GET /api/projects/1/tasks": () => tasks,
    "PATCH /api/projects/1/tasks/1": (body: Partial<Task>) => {
      tasks = tasks.map((t) => (t.id === 1 ? { ...t, ...body } : t));
      return tasks[0];
    },
    "GET /api/approvals": () => approvals,
    "GET /api/projects/1/approvals?status=pending": () => approvals.filter((a) => a.status === "pending"),
    "POST /api/approvals/5/approve": () => {
      approvals = [{ ...approvals[0], status: "approved" }];
      return approvals[0];
    },
  });
}

describe("project header (AD-108)", () => {
  it("shows the counts and the model in use", async () => {
    setup();
    renderApp("/projects/1/board");
    const line = await screen.findByLabelText("Project summary");
    expect(line).toHaveTextContent("5 agents · 2 open tasks · 1 approval waiting");
    expect(screen.getByLabelText("Model")).toHaveTextContent("claude-opus-5-5 · key ending wxyz");
  });

  it("updates the open task count when a task moves to Done", async () => {
    setup();
    renderApp("/projects/1/board");
    await screen.findByText(/2 open tasks/);
    await userEvent.setup().selectOptions(await screen.findByLabelText("Status of Write the spec"), "done");
    expect(await screen.findByText(/1 open task ·/)).toBeInTheDocument();
  });

  it("updates the approvals count when an approval is decided", async () => {
    setup();
    const view = renderApp("/projects/1/board");
    await screen.findByText(/1 approval waiting/);
    const user = userEvent.setup();
    await user.click(screen.getByRole("link", { name: "1 approval waiting" }));
    await user.click(within(await screen.findByRole("listitem", { name: "Send the newsletter" })).getByRole("button", { name: "Approve" }));
    await screen.findByText("Nothing is waiting for you.");
    await user.click(screen.getByRole("link", { name: "Shop app" }));
    expect(await screen.findByText(/no approvals waiting/)).toBeInTheDocument();
    view.unmount();
  });

  it("points to Settings when there's no LLM key", async () => {
    const { routes } = setup();
    routes["GET /api/projects/1/summary"] = {
      project_id: 1, agents: 0, open_tasks: 0, approvals_waiting: 0, model: "stub", key: { status: "missing", last4: null, source: null, provider: null },
    };
    renderApp("/projects/1/board");
    expect(await screen.findByRole("link", { name: "No LLM key. Add one in Settings" })).toHaveAttribute("href", "/settings");
  });
});
