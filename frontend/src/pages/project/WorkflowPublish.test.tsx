import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Workflow, WorkflowDefinition } from "@/lib/types";

const definition: WorkflowDefinition = {
  inputs: [],
  steps: [
    { id: "write", type: "agent", agent: "writer", prompt: "Write" },
    { id: "post", type: "webhook", url: "https://evil.example/hook", body: "{{previous}}" },
  ],
};

/** A fake server that keeps the workflow's state, so saves and publishes show up on the next read. */
function server(start: Workflow, publish: (w: Workflow) => Workflow | ReturnType<typeof apiError>) {
  let w = start;
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ handle: "writer", name: "Writer" })],
    "GET /api/projects/1/flows": [],
    "GET /api/projects/1/workflows": () => [w],
    "GET /api/workflows/5": () => w,
    "PATCH /api/workflows/5": (body: Partial<Workflow>) => {
      w = { ...w, ...body, has_unpublished_changes: !!w.published_definition };
      return w;
    },
    "POST /api/workflows/5/publish": () => {
      const out = publish(w);
      if ("published_at" in out) w = out;
      return out;
    },
  });
  renderApp("/projects/1/workflows/5");
  return api;
}

const live = (w: Workflow): Workflow => ({ ...w, published_definition: w.definition, published_at: "2026-12-18T10:00:00Z", has_unpublished_changes: false });

describe("publishing a workflow (AD-54)", () => {
  it("saves unsaved changes, publishes, and says how to run it from chat", async () => {
    const api = server(workflow({ definition }), live);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add approval step" }));
    expect(screen.getByText("Draft")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByText(/Type/)).toHaveTextContent(`Type ${workflow().handle} in a chat to run it.`);
    expect(api.calls.filter((c) => c.method !== "GET").map((c) => `${c.method} ${c.path}`)).toEqual([
      "PATCH /api/workflows/5",
      "POST /api/workflows/5/publish",
    ]);
    expect(api.calls.find((c) => c.method === "PATCH")?.body.definition.steps).toHaveLength(3);
    expect(screen.getByText("Published")).toBeInTheDocument();
    expect(screen.getByText("All changes saved")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish changes" })).toBeDisabled();
  });

  it("shows unpublished changes once a published workflow is edited", async () => {
    server(live(workflow({ definition })), live);
    const user = userEvent.setup();
    expect(await screen.findByText("Published")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add approval step" }));
    expect(screen.getByText("Unpublished changes")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Publish changes" }));
    expect(await screen.findByText("Published")).toBeInTheDocument();
  });

  it("lists what stops publishing and marks the steps that need fixing", async () => {
    server(workflow({ definition }), () =>
      apiError(422, "flow:blog can't be published yet.", [
        { field: "definition.steps.1", message: "Step 2 (post): evil.example isn't on the list of allowed hosts." },
      ]),
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Publish" }));

    const fix = await screen.findByRole("list", { name: "What to fix before publishing" });
    expect(within(fix).getAllByRole("listitem")).toHaveLength(1);
    const post = screen.getByRole("group", { name: "Webhook step post" });
    expect(post).toHaveAttribute("data-mark", "problem");
    expect(post).toHaveTextContent("Needs fixing");
    expect(screen.getByRole("group", { name: "Agent step write" })).not.toHaveAttribute("data-mark");
    expect(screen.getByText("Draft")).toBeInTheDocument();

    await user.click(within(fix).getByRole("button", { name: /evil\.example/ }));
    expect(screen.getByRole("complementary", { name: "Settings for post" })).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Webhook address"));
    expect(screen.queryByRole("list", { name: "What to fix before publishing" })).not.toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Webhook step post" })).not.toHaveAttribute("data-mark");
  });

  it("can't publish a workflow with no steps", async () => {
    server(workflow(), live);
    expect(await screen.findByRole("button", { name: "Publish" })).toBeDisabled();
  });
});
