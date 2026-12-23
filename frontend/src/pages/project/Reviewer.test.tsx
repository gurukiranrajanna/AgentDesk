import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, approval, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Message, Project } from "@/lib/types";

const pm = agent({ id: 1, handle: "pm", name: "Product manager" });
const tester = agent({ id: 2, handle: "tester", name: "Tester" });

function chat(stored: Message[], extra: Record<string, unknown> = {}) {
  return fakeApi({
    ...signedIn,
    "GET /api/projects/1": project({ evaluator_agent_id: 2 }),
    "GET /api/projects/1/agents": [pm, tester],
    "GET /api/projects/1/messages": { items: stored.slice().reverse(), next_cursor: null },
    ...extra,
  });
}

describe("reviewer verdicts in chat (AD-160)", () => {
  it("shows a concern and its reasons under the reply", async () => {
    chat([
      message({ id: 1, content: "@pm plan the login page" }),
      message({
        id: 2, sender_type: "agent", agent_id: 1, content: "Plan: build the form.",
        evaluation: { verdict: "concern", reasoning: "It never says how the form is tested.", evaluator_agent_id: 2, model: "stub" },
      }),
    ]);
    renderApp("/projects/1");
    const reply = await screen.findByRole("listitem", { name: "Message 2" });
    const review = within(reply).getByRole("note", { name: "Review" });
    expect(review).toHaveTextContent("@tester has a concern");
    expect(review).toHaveTextContent("It never says how the form is tested.");
  });

  it("says when the reply passed, and shows nothing when there was no review", async () => {
    chat([
      message({ id: 1, sender_type: "agent", agent_id: 1, content: "Done.",
        evaluation: { verdict: "pass", reasoning: "", evaluator_agent_id: 2, model: "stub" } }),
      message({ id: 2, sender_type: "agent", agent_id: 1, content: "Also done." }),
    ]);
    renderApp("/projects/1");
    const first = await screen.findByRole("listitem", { name: "Message 1" });
    expect(within(first).getByRole("note", { name: "Review" })).toHaveTextContent("Checked by @tester: looks right");
    expect(within(screen.getByRole("listitem", { name: "Message 2" })).queryByRole("note")).not.toBeInTheDocument();
  });

  it("shows the verdict on the approval card", async () => {
    chat([message({ id: 1, sender_type: "system", content: "@pm asks for your approval: deploy", approval_id: 7 })], {
      "GET /api/projects/1/approvals": [
        approval({ id: 7, description: "deploy", evaluation: { verdict: "concern", reasoning: "No rollback plan.", evaluator_agent_id: 2, model: "stub" } }),
      ],
    });
    renderApp("/projects/1");
    const card = await screen.findByRole("listitem", { name: "Message 1" });
    expect(await within(card).findByRole("note", { name: "Review" })).toHaveTextContent("No rollback plan.");
    expect(within(card).getByRole("button", { name: "Approve" })).toBeInTheDocument();
  });
});

describe("reviewer picker (AD-160)", () => {
  it("turns the reviewer on and off", async () => {
    let current: Project = project({ evaluator_agent_id: null });
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects/1": () => current,
      "GET /api/projects/1/agents": [pm, tester],
      "PATCH /api/projects/1": (body: Partial<Project>) => (current = { ...current, ...body }),
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    const picker = await screen.findByLabelText("Reviewer");
    expect(picker).toHaveValue("");
    await user.selectOptions(picker, "@tester (Tester)");
    expect(await screen.findByLabelText("Reviewer")).toHaveValue("2");
    await user.selectOptions(screen.getByLabelText("Reviewer"), "Off");
    const patches = calls.filter((c) => c.method === "PATCH").map((c) => c.body);
    expect(patches).toEqual([{ evaluator_agent_id: 2 }, { evaluator_agent_id: null }]);
  });
});
