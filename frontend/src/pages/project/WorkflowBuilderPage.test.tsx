import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Workflow } from "@/lib/types";

function routes(w: Workflow) {
  return {
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ handle: "writer", name: "Writer" })],
    "GET /api/projects/1/flows": [],
    "GET /api/projects/1/workflows": [w],
    "GET /api/workflows/5": w,
    "PATCH /api/workflows/5": (body: Partial<Workflow>) => ({ ...w, ...body }),
  };
}

const canvas = () => screen.getByRole("group", { name: "Workflow canvas" });

describe("workflow builder canvas (AD-52)", () => {
  it("builds and saves a three-step workflow without writing code", async () => {
    const api = fakeApi(routes(workflow()));
    renderApp("/projects/1/workflows/5");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add agent step" }));
    await user.click(screen.getByRole("button", { name: "Add approval step" }));
    await user.click(screen.getByRole("button", { name: "Add webhook step" }));

    expect(within(canvas()).getByRole("group", { name: "Agent step agent_1" })).toHaveTextContent("Asks @writer");
    expect(within(canvas()).getByRole("group", { name: "Approval step approval_1" })).toHaveTextContent("Waits for your approval");
    expect(screen.getByRole("button", { name: "Remove arrow from agent_1 to approval_1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove arrow from approval_1 to webhook_1" })).toBeInTheDocument();
    expect(screen.getByText("Changes not saved")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save draft" }));
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
    const body = api.calls.find((c) => c.method === "PATCH")?.body;
    expect(body.definition.steps.map((s: { id: string }) => s.id)).toEqual(["agent_1", "approval_1", "webhook_1"]);
    expect(body.definition.steps[0]).toMatchObject({ type: "agent", agent: "writer" });
    expect(body.definition.layout.edges).toEqual([["agent_1", "approval_1"], ["approval_1", "webhook_1"]]);
    expect(Object.keys(body.definition.layout.positions)).toHaveLength(3);
  });

  it("redraws an arrow to change the order the steps run in", async () => {
    const steps = [
      { id: "first", type: "approval" as const, message: "1" },
      { id: "second", type: "approval" as const, message: "2" },
    ];
    const api = fakeApi(routes(workflow({ definition: { inputs: [], steps } })));
    renderApp("/projects/1/workflows/5");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Remove arrow from first to second" }));
    expect(screen.getByRole("button", { name: "Arrow into first" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Arrow out of second" }));
    expect(screen.getByText(/Now press the left-hand dot of the step that should run after second/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Arrow into first" }));
    expect(screen.getByRole("button", { name: "Remove arrow from second to first" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await screen.findByText("All changes saved");
    const body = api.calls.find((c) => c.method === "PATCH")?.body;
    expect(body.definition.steps.map((s: { id: string }) => s.id)).toEqual(["second", "first"]);
  });

  it("moves a step by dragging or with the arrow keys, and deletes one", async () => {
    const steps = [{ id: "only", type: "approval" as const, message: "1" }];
    const w = workflow({ definition: { inputs: [], steps, layout: { positions: { only: { x: 100, y: 100 } }, edges: [] } } });
    const api = fakeApi(routes(w));
    renderApp("/projects/1/workflows/5");
    const node = await screen.findByRole("group", { name: "Approval step only" });
    expect(node).toHaveStyle({ left: "100px", top: "100px" });

    const handle = within(node).getByText("only");
    fireEvent.pointerDown(handle, { clientX: 10, clientY: 10, pointerId: 1 });
    fireEvent.pointerMove(handle, { clientX: 70, clientY: 50, pointerId: 1 });
    fireEvent.pointerUp(handle, { pointerId: 1 });
    expect(node).toHaveStyle({ left: "160px", top: "140px" });

    node.focus();
    const user = userEvent.setup();
    await user.keyboard("{ArrowDown}");
    expect(node).toHaveStyle({ top: "156px" });

    await user.click(within(node).getByRole("button", { name: "Delete step only" }));
    expect(screen.queryByRole("group", { name: "Approval step only" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await screen.findByText("All changes saved");
    expect(api.calls.find((c) => c.method === "PATCH")?.body.definition.steps).toEqual([]);
  });

  it("starts an empty workflow with a prompt to add a step", async () => {
    fakeApi(routes(workflow()));
    renderApp("/projects/1/workflows/5");
    expect(await screen.findByText(/Add a first step/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save draft" })).toBeDisabled();
  });
});
