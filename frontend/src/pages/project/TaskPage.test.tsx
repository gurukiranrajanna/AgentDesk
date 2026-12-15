import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, artifact, project, run, task } from "@/test/data";
import { signedIn } from "@/test/session";
import type { TaskDetail } from "@/lib/types";

function setup() {
  let detail: TaskDetail = {
    ...task({ id: 4, title: "Build login", description: "Email and password.", status: "in_progress", owner_agent_id: 1 }),
    artifacts: [
      artifact({ id: 7, title: "Login spec", task_id: 4, state: "approved" }),
      artifact({ id: 8, title: "auth.py", kind: "code", task_id: 4, content: "def login(): ..." }),
    ],
    runs: [run({ id: 3, agent_id: 1, task_id: 4, model: "claude-opus-5-5" })],
  };
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "se1", name: "Software Engineer" })],
    "GET /api/projects/1/tasks/4": () => detail,
    "PATCH /api/projects/1/tasks/4": (body: Partial<TaskDetail>) => {
      detail = { ...detail, ...body };
      return detail;
    },
    "GET /api/projects/1/approvals?status=pending": [],
    "GET /api/projects/1/artifacts/8": artifact({ id: 8, title: "auth.py", kind: "code", task_id: 4, content: "def login(): ..." }),
    "GET /api/projects/1/artifacts/8/versions": [],
    "GET /api/projects/1/artifacts/7": artifact({ id: 7, title: "Login spec", task_id: 4, state: "approved", content: "The spec" }),
    "GET /api/projects/1/artifacts/7/versions": [],
  });
  return api;
}

describe("task detail (AD-29)", () => {
  it("shows the description, artifacts and run log", async () => {
    setup();
    renderApp("/projects/1/tasks/4");
    expect(await screen.findByRole("heading", { name: "Build login" })).toBeInTheDocument();
    expect(screen.getByText("Email and password.")).toBeInTheDocument();
    expect(screen.getByLabelText("Status")).toHaveValue("in_progress");
    const arts = screen.getByRole("region", { name: "Artifacts" });
    expect(within(arts).getAllByRole("link").map((l) => l.textContent)).toEqual(["Login spec", "auth.py"]);
    const runs = screen.getByRole("region", { name: "Run log" });
    expect(within(runs).getByRole("listitem", { name: "Run 3" })).toHaveTextContent("claude-opus-5-5");
  });

  it("opens every linked artifact from the task", async () => {
    setup();
    for (const [name, text] of [["Login spec", "The spec"], ["auth.py", "def login(): ..."]]) {
      const view = renderApp("/projects/1/tasks/4");
      const arts = await screen.findByRole("region", { name: "Artifacts" });
      await userEvent.setup().click(within(arts).getByRole("link", { name }));
      expect(await screen.findByLabelText("Artifact content")).toHaveTextContent(text);
      view.unmount();
    }
  });

  it("changes the status and the description", async () => {
    const { calls } = setup();
    renderApp("/projects/1/tasks/4");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Status"), "in_review");
    await user.click(screen.getByRole("button", { name: "Edit description" }));
    const box = screen.getByRole("textbox", { name: "Description" });
    await user.clear(box);
    await user.type(box, "Email, password and a reset link.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Email, password and a reset link.")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      { status: "in_review" },
      { description: "Email, password and a reset link." },
    ]);
  });

  it("opens from its card on the board", async () => {
    const { routes } = setup();
    routes["GET /api/projects/1/tasks"] = [task({ id: 4, title: "Build login" })];
    routes["GET /api/projects/1/artifacts"] = [];
    renderApp("/projects/1/board");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Build login" }));
    expect(await screen.findByText("Email and password.")).toBeInTheDocument();
  });
});
