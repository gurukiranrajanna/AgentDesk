import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { project, workflow } from "@/test/data";
import { signedIn } from "@/test/session";
import type { WorkflowDefinition } from "@/lib/types";

const base = { ...signedIn, "GET /api/projects/1": project(), "GET /api/projects/1/agents": [], "GET /api/projects/1/flows": [] };
const twoSteps: WorkflowDefinition = {
  inputs: [],
  steps: [
    { id: "write", type: "agent", agent: "writer", prompt: "Write" },
    { id: "check", type: "approval", message: "Ok?" },
  ],
};

describe("workflow list (AD-112)", () => {
  it("lists workflows with their status", async () => {
    fakeApi({
      ...base,
      "GET /api/projects/1/workflows": [
        workflow({ id: 1, name: "digest", handle: "@flow:digest", description: "Weekly news", definition: twoSteps }),
        workflow({ id: 2, name: "publish", handle: "@flow:publish", published_definition: twoSteps, has_unpublished_changes: false }),
        workflow({ id: 3, name: "triage", handle: "@flow:triage", published_definition: twoSteps, has_unpublished_changes: true }),
      ],
    });
    renderApp("/projects/1/workflows");
    const digest = await screen.findByRole("listitem", { name: "digest" });
    expect(digest).toHaveTextContent("@flow:digest");
    expect(digest).toHaveTextContent("Weekly news · 2 steps");
    expect(digest).toHaveTextContent("Draft");
    expect(screen.getByRole("listitem", { name: "publish" })).toHaveTextContent("Published");
    expect(screen.getByRole("listitem", { name: "triage" })).toHaveTextContent("Unpublished changes");
    expect(within(digest).getByRole("link")).toHaveAttribute("href", "/projects/1/workflows/1");
  });

  it("is a section of the project and says when there are none", async () => {
    fakeApi({ ...base, "GET /api/projects/1/messages": { items: [], next_cursor: null }, "GET /api/projects/1/workflows": [] });
    renderApp("/projects/1");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Workflows" }));
    expect(await screen.findByText("No workflows yet")).toBeInTheDocument();
  });

  it("makes a new workflow, which appears in the list and opens in the builder", async () => {
    const made = workflow({ id: 9, name: "weekly-digest", handle: "@flow:weekly-digest" });
    let list = [] as ReturnType<typeof workflow>[];
    const api = fakeApi({
      ...base,
      "GET /api/projects/1/workflows": () => list,
      "POST /api/projects/1/workflows": () => {
        list = [made];
        return made;
      },
      "GET /api/workflows/9": made,
    });
    renderApp("/projects/1/workflows");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New workflow" }));
    await user.type(screen.getByLabelText("Name"), "Weekly-Digest");
    await user.type(screen.getByLabelText("What it does (optional)"), "News");
    await user.click(screen.getByRole("button", { name: "Create and open" }));

    expect(await screen.findByRole("heading", { name: "@flow:weekly-digest" })).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === "POST")?.body).toEqual({ name: "weekly-digest", description: "News" });

    await user.click(within(screen.getByRole("navigation", { name: "Project sections" })).getByRole("link", { name: "Workflows" }));
    expect(await screen.findByRole("listitem", { name: "weekly-digest" })).toBeInTheDocument();
  });

  it("shows why a name was refused", async () => {
    fakeApi({
      ...base,
      "GET /api/projects/1/workflows": [],
      "POST /api/projects/1/workflows": () => {
        throw apiError(409, "This project already has an n8n flow called standup, so @flow:standup is taken.", [
          { field: "name", message: "Pick another name." },
        ]);
      },
    });
    renderApp("/projects/1/workflows");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New workflow" }));
    await user.type(screen.getByLabelText("Name"), "standup");
    await user.click(screen.getByRole("button", { name: "Create and open" }));
    expect(await screen.findByText("Pick another name.")).toBeInTheDocument();
  });
});
