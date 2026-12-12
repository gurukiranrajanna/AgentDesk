import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { FakeEventSource } from "@/test/fakeEventSource";
import { renderApp } from "@/test/render";
import { flow, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import { flowMessage } from "./FlowLauncher";
import type { Message } from "@/lib/types";

const createIssue = flow({
  id: 1,
  name: "create-issue",
  handle: "@flow:create-issue",
  description: "Open a GitHub issue",
  inputs: [
    { name: "title", description: "Issue title", required: true },
    { name: "body", description: "", required: false },
  ],
});
const standup = flow({ id: 2, name: "daily-standup", handle: "@flow:daily-standup", inputs: [], needs_approval: false });

function setup() {
  const list: Message[] = [];
  return fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [],
    "GET /api/projects/1/flows": [createIssue, standup],
    "GET /api/projects/1/messages": () => ({ items: list.slice().reverse(), next_cursor: null }),
    "POST /api/projects/1/messages": (body: { content: string }) => {
      const m = message({ id: list.length + 1, content: body.content });
      list.push(m);
      return m;
    },
  });
}

describe("flow launcher (AD-104)", () => {
  it("picking create-issue and filling its title starts the flow", async () => {
    const { calls } = setup();
    renderApp("/projects/1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Run a flow" }));
    await user.click(await screen.findByRole("button", { name: /@flow:create-issue/ }));
    const start = screen.getByRole("button", { name: "Start @flow:create-issue" });
    expect(start).toBeDisabled(); // title is required
    await user.type(screen.getByLabelText("title"), "Login button is misaligned");
    await user.click(start);

    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      content: "@flow:create-issue\ntitle: Login button is misaligned",
      task_id: null,
    });
    expect(FakeEventSource.last().url).toBe("/api/projects/1/messages/1/stream");
    act(() => FakeEventSource.last().emit("run", { run_id: 3, agent_id: null, handle: "flow:create-issue", depth: 0 }));
    expect(await screen.findByRole("listitem", { name: "Reply from @flow:create-issue" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Run a flow" })).not.toBeInTheDocument();
  });

  it("starts a flow with no inputs as soon as it's picked", async () => {
    const { calls } = setup();
    renderApp("/projects/1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Run a flow" }));
    await user.click(await screen.findByRole("button", { name: /@flow:daily-standup/ }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body.content).toBe("@flow:daily-standup"));
  });

  it("writes one line per filled input and folds line breaks", () => {
    expect(flowMessage(createIssue, { title: "A\nB", body: "  " })).toBe("@flow:create-issue\ntitle: A B");
    expect(flowMessage(createIssue, { title: "A", body: "more" })).toBe("@flow:create-issue\ntitle: A\nbody: more");
  });
});
