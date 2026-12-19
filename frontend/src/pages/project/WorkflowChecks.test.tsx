import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { WorkflowDefinition } from "@/lib/types";

function open(definition: WorkflowDefinition) {
  const w = workflow({ definition });
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ handle: "writer", name: "Writer" })],
    "GET /api/projects/1/flows": [],
    "GET /api/projects/1/workflows": [w],
    "GET /api/workflows/5": w,
    "PATCH /api/workflows/5": (body: object) => ({ ...w, ...body }),
  });
  renderApp("/projects/1/workflows/5");
  return api;
}

const steps: WorkflowDefinition["steps"] = [
  { id: "first", type: "approval", message: "1" },
  { id: "second", type: "approval", message: "2" },
];
const fixList = () => screen.queryByRole("list", { name: "What to fix before publishing" });

describe("builder checks before publishing (AD-56)", () => {
  it("won't publish a workflow whose arrows go round in a loop", async () => {
    const api = open({ inputs: [], steps, layout: { positions: {}, edges: [["first", "second"], ["second", "first"]] } });
    const publish = await screen.findByRole("button", { name: "Publish" });
    expect(publish).toBeDisabled();
    expect(within(fixList()!).getByText(/go round in a loop \(first → second → first\)/)).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Approval step first" })).toHaveAttribute("data-mark", "problem");
    expect(screen.getByRole("group", { name: "Approval step second" })).toHaveAttribute("data-mark", "problem");

    await userEvent.setup().click(screen.getByRole("button", { name: "Remove arrow from second to first" }));
    expect(fixList()).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish" })).toBeEnabled();
    expect(api.calls.some((c) => c.path.endsWith("/publish"))).toBe(false);
  });

  it("flags a step that isn't joined and an input that doesn't exist, and opens the step from the list", async () => {
    open({
      inputs: [],
      steps: [...steps, { id: "third", type: "agent", agent: "writer", prompt: "About {{inputs.topic}}" }],
      layout: { positions: {}, edges: [["first", "second"]] },
    });
    const user = userEvent.setup();
    const list = await screen.findByRole("list", { name: "What to fix before publishing" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Step 3 (third) uses {{inputs.topic}}, but there's no input called topic.",
      "Step 3 (third) isn't joined to the other steps.",
    ]);
    await user.click(within(list).getAllByRole("button")[0]);
    expect(screen.getByRole("complementary", { name: "Settings for third" })).toBeInTheDocument();
  });
});
