import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi, Reply } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, approval, artifact, project, task } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Approval, Artifact, Task } from "@/lib/types";

/** A DataTransfer good enough for HTML5 drag and drop in jsdom. */
function dataTransfer() {
  const store = new Map<string, string>();
  return {
    setData: (t: string, v: string) => store.set(t, v),
    getData: (t: string) => store.get(t) ?? "",
    get types() {
      return [...store.keys()];
    },
    dropEffect: "none",
    effectAllowed: "all",
  };
}

function drag(card: HTMLElement, column: HTMLElement) {
  const dt = dataTransfer();
  fireEvent.dragStart(card, { dataTransfer: dt });
  fireEvent.dragOver(column, { dataTransfer: dt });
  fireEvent.drop(column, { dataTransfer: dt });
}

function setup(start: Task[], extra: Record<string, unknown> = {}, arts: Artifact[] = []) {
  let list = start;
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "se1", name: "Software Engineer" })],
    "GET /api/projects/1/tasks": () => list,
    "GET /api/projects/1/artifacts": () => arts,
    "GET /api/projects/1/approvals?status=pending": [],
    ...extra,
  });
  api.routes["PATCH /api/projects/1/tasks/1"] = (body: Partial<Task>) => {
    list = list.map((t) => (t.id === 1 ? { ...t, ...body } : t));
    return list.find((t) => t.id === 1);
  };
  return api;
}

describe("task board (AD-78)", () => {
  it("shows four columns with their cards", async () => {
    setup([task({ id: 1, title: "Write the spec", owner_agent_id: 1 }), task({ id: 2, title: "Ship it", status: "done" })]);
    renderApp("/projects/1/board");
    const todo = await screen.findByRole("region", { name: "To Do" });
    const columns = screen.getAllByRole("region").filter((r) => r.hasAttribute("data-status"));
    expect(columns.map((r) => r.getAttribute("aria-label"))).toEqual(["To Do", "In Progress", "In Review", "Done"]);
    const card = await within(todo).findByRole("article", { name: "Write the spec" });
    expect(card).toHaveTextContent("@se1");
    expect(within(screen.getByRole("region", { name: "Done" })).getByRole("article", { name: "Ship it" })).toBeInTheDocument();
  });

  it("dragging a card to another column changes its status", async () => {
    const { calls } = setup([task({ id: 1, title: "Write the spec" })]);
    renderApp("/projects/1/board");
    const card = await screen.findByRole("article", { name: "Write the spec" });
    drag(card, screen.getByRole("region", { name: "In Review" }));
    const review = screen.getByRole("region", { name: "In Review" });
    expect(await within(review).findByRole("article", { name: "Write the spec" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")).toMatchObject({ path: "/api/projects/1/tasks/1", body: { status: "in_review" } });
  });

  it("puts the card back when the move fails", async () => {
    const { routes } = setup([task({ id: 1, title: "Write the spec" })]);
    routes["PATCH /api/projects/1/tasks/1"] = () => {
      throw new Reply(409, { error: { code: "conflict", message: "That move isn't allowed." } });
    };
    renderApp("/projects/1/board");
    drag(await screen.findByRole("article", { name: "Write the spec" }), screen.getByRole("region", { name: "Done" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That move isn't allowed.");
    expect(within(screen.getByRole("region", { name: "To Do" })).getByRole("article", { name: "Write the spec" })).toBeInTheDocument();
  });

  it("moves a card without a mouse using its status menu", async () => {
    const { calls } = setup([task({ id: 1, title: "Write the spec" })]);
    renderApp("/projects/1/board");
    await userEvent.setup().selectOptions(await screen.findByLabelText("Status of Write the spec"), "in_progress");
    expect(await within(screen.getByRole("region", { name: "In Progress" })).findByRole("article", { name: "Write the spec" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "in_progress" });
  });

  it("adds a task to To Do", async () => {
    const { calls, routes } = setup([]);
    let list: Task[] = [];
    routes["GET /api/projects/1/tasks"] = () => list;
    routes["POST /api/projects/1/tasks"] = (body: { title: string }) => {
      list = [task({ id: 5, title: body.title })];
      return list[0];
    };
    renderApp("/projects/1/board");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New task"), "Design the logo");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(await within(screen.getByRole("region", { name: "To Do" })).findByRole("article", { name: "Design the logo" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ title: "Design the logo" });
  });
});

describe("artifact approve and reject on the board card (AD-106)", () => {
  it("approving a reviewed artifact from its card moves it to approved and the card updates", async () => {
    let arts = [artifact({ id: 3, title: "Login brief", task_id: 1, state: "reviewed" })];
    let pending: Approval[] = [];
    setup([task({ id: 1, title: "Write the spec", status: "in_review" })], {
      "GET /api/projects/1/artifacts": () => arts,
      "GET /api/projects/1/approvals?status=pending": () => pending,
      "POST /api/projects/1/artifacts/3/state": () => {
        pending = [approval({ id: 2, artifact_id: 3 })];
        return { artifact: arts[0], approval_id: 2 };
      },
      "POST /api/approvals/2/approve": () => {
        pending = [];
        arts = [{ ...arts[0], state: "approved" }];
        return approval({ id: 2, status: "approved" });
      },
    });
    renderApp("/projects/1/board");
    const card = await screen.findByRole("article", { name: "Write the spec" });
    expect(await within(card).findByText("Reviewed")).toBeInTheDocument();
    await userEvent.setup().click(within(card).getByRole("button", { name: "Approve “Login brief”" }));
    expect(await within(card).findByText("Approved")).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
  });
});
