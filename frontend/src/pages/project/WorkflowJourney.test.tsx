import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Workflow, WorkflowDefinition } from "@/lib/types";

/**
 * AD-132: one workflow built in the browser from start to finish, against a fake server that keeps its state:
 * created from the list, drawn on the canvas, set up in the side panel, checked, and published.
 */
describe("building a workflow from start to finish (AD-132)", () => {
  it("creates, builds, fixes and publishes a workflow", async () => {
    let w: Workflow | undefined;
    const api = fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [agent({ handle: "writer", name: "Writer" })],
      "GET /api/projects/1/flows": [],
      "GET /api/projects/1/workflows": () => (w ? [w] : []),
      "POST /api/projects/1/workflows": (body: { name: string; description: string }) => {
        w = workflow({ id: 5, name: body.name, handle: `@flow:${body.name}`, description: body.description });
        return w;
      },
      "GET /api/workflows/5": () => w,
      "PATCH /api/workflows/5": (body: { definition: WorkflowDefinition }) => (w = { ...w!, ...body, has_unpublished_changes: !!w!.published_definition }),
      "POST /api/workflows/5/publish": () =>
        (w = { ...w!, published_definition: w!.definition, published_at: "2026-12-18T10:00:00Z", has_unpublished_changes: false }),
    });
    renderApp("/projects/1/workflows");
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "New workflow" }));
    await user.type(screen.getByLabelText("Name"), "blog");
    await user.click(screen.getByRole("button", { name: "Create and open" }));
    expect(await screen.findByRole("heading", { name: "@flow:blog" })).toBeInTheDocument();

    // Two steps, joined in the order they were added.
    await user.click(screen.getByRole("button", { name: "Add agent step" }));
    await user.click(screen.getByRole("button", { name: "Add webhook step" }));
    expect(screen.getByRole("button", { name: "Remove arrow from agent_1 to webhook_1" })).toBeInTheDocument();

    // Ask about an input that doesn't exist yet: the builder flags it and won't publish.
    await user.click(screen.getByRole("group", { name: "Agent step agent_1" }));
    const prompt = screen.getByLabelText("What to ask");
    await user.clear(prompt);
    await user.type(prompt, "Write about {{{{inputs.topic}}");
    const fix = screen.getByRole("list", { name: "What to fix before publishing" });
    expect(fix).toHaveTextContent("there's no input called topic");
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();

    // Add the input from the side panel, and point the webhook somewhere real.
    await user.click(screen.getByRole("button", { name: "Close step settings" }));
    await user.click(screen.getByRole("button", { name: "Add an input" }));
    const input = screen.getByRole("listitem", { name: "Input 1" });
    await user.clear(within(input).getByLabelText("Name"));
    await user.type(within(input).getByLabelText("Name"), "topic");
    expect(screen.queryByRole("list", { name: "What to fix before publishing" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("group", { name: "Webhook step webhook_1" }));
    await user.clear(screen.getByLabelText("Webhook address"));
    await user.type(screen.getByLabelText("Webhook address"), "https://n8n.example.com/webhook/blog");

    // Publish saves and makes it live.
    await user.click(screen.getByRole("button", { name: "Publish" }));
    expect(await screen.findByText(/in a chat to run it/)).toBeInTheDocument();
    expect(screen.getByText("Published")).toBeInTheDocument();
    const saved = api.calls.filter((c) => c.method === "PATCH").at(-1)!.body.definition as WorkflowDefinition;
    expect(saved.inputs.map((i) => i.name)).toEqual(["topic"]);
    expect(saved.steps).toMatchObject([
      { id: "agent_1", agent: "writer", prompt: "Write about {{inputs.topic}}" },
      { id: "webhook_1", url: "https://n8n.example.com/webhook/blog" },
    ]);
    expect(saved.layout?.edges).toEqual([["agent_1", "webhook_1"]]);

    // Back on the list it shows as published.
    await user.click(screen.getByRole("link", { name: "All workflows" }));
    expect(within(await screen.findByRole("listitem", { name: "blog" })).getByText("Published")).toBeInTheDocument();
  });
});
