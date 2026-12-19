import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Message } from "@/lib/types";

function setup(stored: Message[]) {
  const list = stored.slice();
  return fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "ceo", name: "CEO" })],
    "GET /api/projects/1/messages": () => ({ items: list.slice().reverse(), next_cursor: null }),
    "POST /api/projects/1/messages": (body: { content: string; slack_thread_id?: number }) => {
      const m = message({ id: list.length + 1, content: body.content, slack_thread_id: body.slack_thread_id ?? null });
      list.push(m);
      return m;
    },
  });
}

describe("Slack threads in the chat (AD-60)", () => {
  it("marks messages from a Slack thread and replies there on request", async () => {
    const { calls } = setup([
      message({ id: 1, content: "@ceo what's next?", slack_thread_id: 7 }),
      message({ id: 2, sender_type: "agent", agent_id: 1, content: "The pricing page.", slack_thread_id: 7 }),
      message({ id: 3, content: "@ceo a web-only note" }),
    ]);
    renderApp("/projects/1");
    const items = await screen.findAllByRole("listitem", { name: /Message/ });
    expect(within(items[0]).getByText("Slack")).toBeInTheDocument();
    expect(within(items[2]).queryByText("Slack")).not.toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(within(items[1]).getByRole("button", { name: "Reply in Slack thread" }));
    expect(screen.getByRole("status")).toHaveTextContent("goes to Slack too");
    await user.type(screen.getByLabelText("Message"), "@ceo go ahead{Enter}");
    await screen.findByText("@ceo go ahead");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      content: "@ceo go ahead",
      task_id: null,
      slack_thread_id: 7,
    });

    await user.click(screen.getByRole("button", { name: "Stop replying in Slack" }));
    await user.type(screen.getByLabelText("Message"), "@ceo web only{Enter}");
    await screen.findByText("@ceo web only");
    expect(calls.filter((c) => c.method === "POST").at(-1)?.body).toEqual({ content: "@ceo web only", task_id: null });
  });
});
