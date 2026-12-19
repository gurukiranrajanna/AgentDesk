import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Workflow, WorkflowDefinition } from "@/lib/types";

const definition: WorkflowDefinition = {
  inputs: [{ name: "topic", description: "", required: true }],
  steps: [
    { id: "write", type: "agent", agent: "writer", prompt: "Write about {{inputs.topic}}", retries: 0 },
    { id: "check", type: "approval", message: "Post this?\n\n{{steps.write}}" },
    { id: "post", type: "webhook", url: "https://n8n.example.com/hook", body: "{{steps.write}}", retries: 0 },
  ],
};

function open(w: Workflow = workflow({ definition })) {
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "writer", name: "Writer" }), agent({ id: 2, handle: "editor", name: "Editor" })],
    "GET /api/projects/1/flows": [],
    "GET /api/projects/1/workflows": [w],
    "GET /api/workflows/5": w,
    "PATCH /api/workflows/5": (body: Partial<Workflow>) => ({ ...w, ...body }),
  });
  renderApp("/projects/1/workflows/5");
  return api;
}

const node = (name: string) => screen.findByRole("group", { name });
const saved = (api: ReturnType<typeof open>) => api.calls.filter((c) => c.method === "PATCH").at(-1)?.body.definition;

describe("step settings panel (AD-53)", () => {
  it("changes an agent step, and the change shows on the canvas straight away", async () => {
    const api = open();
    const user = userEvent.setup();
    await user.click(await node("Agent step write"));
    const panel = screen.getByRole("complementary", { name: "Settings for write" });

    await user.selectOptions(within(panel).getByLabelText("Agent"), "editor");
    expect(await node("Agent step write")).toHaveTextContent("Asks @editor");
    await user.type(within(panel).getByLabelText("Label"), "Draft the post");
    expect(await node("Agent step Draft the post")).toBeInTheDocument();
    await user.clear(within(panel).getByLabelText("What to ask"));
    await user.type(within(panel).getByLabelText("What to ask"), "Write about tea");
    await user.selectOptions(within(panel).getByLabelText("Tries again if it fails"), "2");

    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await screen.findByText("All changes saved");
    expect(saved(api).steps[0]).toEqual({ id: "write", name: "Draft the post", type: "agent", agent: "editor", prompt: "Write about tea", retries: 2 });
  });

  it("lists what a step can refer to: inputs and earlier steps only", async () => {
    open();
    await userEvent.setup().click(await node("Approval step check"));
    const refs = screen.getByRole("list", { name: "References you can use" });
    expect(within(refs).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["{{previous}}", "{{inputs.topic}}", "{{steps.write}}"]);
  });

  it("renames a step and updates the steps that use its output", async () => {
    const api = open();
    const user = userEvent.setup();
    await user.click(await node("Agent step write"));
    const id = screen.getByLabelText("Step id");
    await user.clear(id);
    expect(screen.getByText(/Start with a letter/)).toBeInTheDocument();
    await user.type(id, "check");
    expect(screen.getByText("Another step is called check.")).toBeInTheDocument();
    await user.clear(id);
    await user.type(id, "draft{Enter}");
    expect(await node("Agent step draft")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Settings for draft" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await screen.findByText("All changes saved");
    const d = saved(api);
    expect(d.steps.map((s: { id: string }) => s.id)).toEqual(["draft", "check", "post"]);
    expect(d.steps[1].message).toBe("Post this?\n\n{{steps.draft}}");
    expect(d.steps[2].body).toBe("{{steps.draft}}");
    expect(d.layout.edges).toEqual([["draft", "check"], ["check", "post"]]);
  });

  it("sets a webhook's address and an approval's question", async () => {
    const api = open();
    const user = userEvent.setup();
    await user.click(await node("Webhook step post"));
    const url = screen.getByLabelText("Webhook address");
    await user.clear(url);
    await user.type(url, "https://hooks.example.org/x");
    expect(await node("Webhook step post")).toHaveTextContent("Calls hooks.example.org");

    await user.click(await node("Approval step check"));
    const message = screen.getByLabelText("What to ask you to approve");
    await user.clear(message);
    await user.type(message, "Ok to post?");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await screen.findByText("All changes saved");
    expect(saved(api).steps[1].message).toBe("Ok to post?");
    expect(saved(api).steps[2].url).toBe("https://hooks.example.org/x");
  });

  it("edits the workflow's inputs when no step is chosen", async () => {
    const api = open();
    const user = userEvent.setup();
    const panel = await screen.findByRole("complementary", { name: "Workflow inputs" });
    await user.click(within(panel).getByRole("button", { name: "Add an input" }));
    const second = within(panel).getByRole("listitem", { name: "Input 2" });
    await user.clear(within(second).getByLabelText("Name"));
    await user.type(within(second).getByLabelText("Name"), "topic");
    expect(within(second).getByText("Each input needs its own name.")).toBeInTheDocument();
    await user.clear(within(second).getByLabelText("Name"));
    await user.type(within(second).getByLabelText("Name"), "tone");
    await user.click(within(second).getByLabelText("Required"));

    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await screen.findByText("All changes saved");
    expect(saved(api).inputs).toEqual([
      { name: "topic", description: "", required: true },
      { name: "tone", description: "", required: false },
    ]);
  });

  it("flags an agent that isn't in the project, and deletes a step from the panel", async () => {
    const steps = [{ id: "ask", type: "agent" as const, agent: "ghost", prompt: "Hi" }];
    open(workflow({ definition: { inputs: [], steps } }));
    const user = userEvent.setup();
    await user.click(await node("Agent step ask"));
    expect(screen.getByText("@ghost isn't in this project.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete this step" }));
    expect(screen.queryByRole("group", { name: "Agent step ask" })).not.toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Workflow inputs" })).toBeInTheDocument();
  });
});
