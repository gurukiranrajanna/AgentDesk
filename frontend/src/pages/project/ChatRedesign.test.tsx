import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, approval, artifact, flow, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import { mentionAt, mentionOptions } from "./ChatPage";
import type { Approval } from "@/lib/types";

const agents = [
  agent({ id: 1, handle: "pm", name: "Product manager", colour: "#ffccdd" }),
  agent({ id: 2, handle: "dev", name: "Developer", colour: "#ccffdd" }),
];

function setup(extra: Record<string, unknown> = {}) {
  return fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": agents,
    "GET /api/projects/1/messages": { items: [], next_cursor: null },
    "GET /api/projects/1/flows": [flow({ id: 1, handle: "@flow:create-issue", name: "create-issue" })],
    ...extra,
  });
}

describe("@ mentions in the composer", () => {
  it("finds the @word just before the caret", () => {
    expect(mentionAt("hi @p", 5)).toEqual({ start: 3, query: "p" });
    expect(mentionAt("@", 1)).toEqual({ start: 0, query: "" });
    expect(mentionAt("mail@pm", 7)).toBeNull();
    expect(mentionAt("@pm done", 8)).toBeNull();
  });

  it("offers agents and switched-on flows by handle", () => {
    const flows = [flow({ id: 1, handle: "@flow:create-issue" }), flow({ id: 2, handle: "@flow:off", enabled: false })];
    expect(mentionOptions(agents, flows, "").map((o) => o.insert)).toEqual(["@pm", "@dev", "@flow:create-issue"]);
    expect(mentionOptions(agents, flows, "d").map((o) => o.insert)).toEqual(["@dev"]);
    expect(mentionOptions(agents, flows, "flow").map((o) => o.insert)).toEqual(["@flow:create-issue"]);
  });

  it("suggests handles as you type @ and fills one in with Enter instead of sending", async () => {
    const { calls } = setup();
    renderApp("/projects/1");
    const user = userEvent.setup();
    const box = await screen.findByRole("combobox", { name: "Message" });
    await screen.findByRole("region", { name: "Team" });
    await user.type(box, "@");
    const list = await screen.findByRole("listbox", { name: "Mention an agent or flow" });
    expect(within(list).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "@pmProduct manager",
      "@devDeveloper",
      expect.stringContaining("@flow:create-issue"),
    ]);
    await user.type(box, "{ArrowDown}");
    expect(within(list).getByRole("option", { selected: true })).toHaveTextContent("@dev");
    await user.type(box, "{Enter}");
    expect(box).toHaveValue("@dev ");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("closes the suggestions with Escape, then Enter sends as usual", async () => {
    const { calls } = setup({
      "POST /api/projects/1/messages": (body: { content: string }) => message({ id: 9, content: body.content }),
    });
    renderApp("/projects/1");
    const user = userEvent.setup();
    const box = await screen.findByRole("combobox", { name: "Message" });
    await screen.findByRole("region", { name: "Team" });
    await user.type(box, "ping @p");
    expect(await screen.findByRole("listbox")).toBeInTheDocument();
    await user.type(box, "{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    await user.type(box, "{Enter}");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ content: "ping @p", task_id: null });
  });
});

describe("approvals in the chat", () => {
  it("lets you approve right in the message that asks", async () => {
    let current: Approval = approval({ id: 7, requested_by_agent_id: 1, description: "publish the launch post" });
    const { calls } = setup({
      "GET /api/projects/1/messages": {
        items: [message({ id: 3, sender_type: "system", approval_id: 7, content: "@pm asks for your approval: publish the launch post" })],
        next_cursor: null,
      },
      "GET /api/projects/1/approvals": () => [current],
      "POST /api/approvals/7/approve": () => {
        current = { ...current, status: "approved", decided_at: "2026-12-12T09:05:00" };
        return current;
      },
    });
    renderApp("/projects/1");
    const item = await screen.findByRole("listitem", { name: "Message 3" });
    expect(within(item).getByText("Needs your approval")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(await within(item).findByRole("button", { name: "Approve" }));
    expect(await within(item).findByText(/^Approved/)).toBeInTheDocument();
    expect(within(item).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/approvals/7/approve")).toBe(true);
  });
});

describe("activity beside the chat", () => {
  it("shows what waits on you and the latest artifacts", async () => {
    setup({
      "GET /api/projects/1/approvals": [
        approval({ id: 1, requested_by_agent_id: 1, description: "Approve doc \"Spec\"" }),
        approval({ id: 2, status: "approved", description: "Old one" }),
      ],
      "GET /api/projects/1/artifacts": [
        artifact({ id: 1, title: "Spec", updated_at: "2026-12-12T09:00:00" }),
        artifact({ id: 2, title: "Launch post", state: "reviewed", updated_at: "2026-12-13T09:00:00" }),
      ],
    });
    renderApp("/projects/1");
    const panel = await screen.findByRole("complementary", { name: "Activity" });
    const waiting = within(panel).getByRole("region", { name: /Waiting for you/ });
    expect(await within(waiting).findByText("Approve doc \"Spec\"")).toBeInTheDocument();
    expect(within(waiting).getByText("Asked by Product manager")).toBeInTheDocument();
    expect(within(waiting).queryByText("Old one")).not.toBeInTheDocument();
    expect(within(waiting).getByRole("link", { name: "See all" })).toHaveAttribute("href", "/approvals");

    const recent = within(panel).getByRole("region", { name: "Recent artifacts" });
    const links = await within(recent).findAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual(["Launch post", "Spec"]);
    expect(within(panel).getByText("Nothing is running.")).toBeInTheDocument();
  });

  it("marks an agent in the sidebar as waiting while it has an approval pending", async () => {
    setup({ "GET /api/projects/1/approvals": [approval({ id: 1, requested_by_agent_id: 2 })] });
    renderApp("/projects/1");
    const team = await screen.findByRole("region", { name: "Team" });
    const dev = (await within(team).findByText("@dev")).closest("li")!;
    expect(await within(dev).findByText("Waiting for you")).toBeInTheDocument();
    const pm = within(team).getByText("@pm").closest("li")!;
    expect(within(pm).getByText("Product manager")).toBeInTheDocument();
  });
});
