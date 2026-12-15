import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, message, project, run } from "@/test/data";
import { signedIn } from "@/test/session";

describe("run log view (AD-102)", () => {
  it("opens the runs a message started, with model, tokens, cost and errors", async () => {
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [agent({ id: 1, handle: "pm" }), agent({ id: 2, handle: "dev", name: "Developer" })],
      "GET /api/projects/1/messages": {
        items: [message({ id: 2, sender_type: "agent", agent_id: 1, content: "Done" }), message({ id: 1, content: "@pm go" })],
        next_cursor: null,
      },
      "GET /api/projects/1/runs?message_id=1": [
        run({ id: 6, agent_id: 2, depth: 1, status: "failed", error: "Daily spend cap reached.", tokens_in: 0, tokens_out: 0 }),
        run({ id: 5, agent_id: 1, model: "claude-opus-5-5", tokens_in: 120, tokens_out: 45, cost_usd: 0.0012, input: "@pm go", output: "Done" }),
      ],
    });
    renderApp("/projects/1");
    const user = userEvent.setup();
    const mine = await screen.findByRole("listitem", { name: "Message 1" });
    expect(within(screen.getByRole("listitem", { name: "Message 2" })).queryByText("Run log")).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.includes("/runs"))).toBe(false);

    await user.click(within(mine).getByRole("button", { name: "Run log" }));
    const runs = await within(mine).findAllByRole("listitem", { name: /Run \d/ });
    expect(runs.map((r) => r.getAttribute("aria-label"))).toEqual(["Run 5", "Run 6"]);
    expect(runs[0]).toHaveTextContent("@pm");
    expect(runs[0]).toHaveTextContent("claude-opus-5-5");
    expect(runs[0]).toHaveTextContent("120 in / 45 out tokens");
    expect(runs[0]).toHaveTextContent("$0.0012");
    expect(runs[1]).toHaveTextContent("@dev");
    expect(runs[1]).toHaveTextContent("handed off, step 1");
    expect(runs[1]).toHaveTextContent("Daily spend cap reached.");

    await user.click(within(mine).getByRole("button", { name: "Hide run log" }));
    expect(within(mine).queryByRole("listitem", { name: "Run 5" })).not.toBeInTheDocument();
  });
});
