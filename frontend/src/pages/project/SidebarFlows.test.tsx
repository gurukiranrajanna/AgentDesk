import { screen, within } from "@testing-library/react";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { flow, project } from "@/test/data";
import { signedIn } from "@/test/session";

describe("flows list in the project sidebar (AD-107)", () => {
  it("shows every flow the project can run, by its @flow handle", async () => {
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [],
      "GET /api/projects/1/messages": { items: [], next_cursor: null },
      "GET /api/projects/1/flows": [
        flow({ id: 1, name: "create-issue", handle: "@flow:create-issue", needs_approval: true }),
        flow({ id: 2, name: "daily-standup", handle: "@flow:daily-standup", needs_approval: false }),
      ],
    });
    renderApp("/projects/1");
    const flows = await screen.findByRole("region", { name: "Flows" });
    const items = await within(flows).findAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual(["@flow:create-issue(asks first)", "@flow:daily-standup"]);
    // Only flows that can run: the API leaves out turned-off ones and ones not on the allowlist.
    expect(calls.find((c) => c.path.startsWith("/api/projects/1/flows"))?.path).toBe("/api/projects/1/flows");
  });

  it("says when there are none", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [],
      "GET /api/projects/1/messages": { items: [], next_cursor: null },
      "GET /api/projects/1/flows": [],
    });
    renderApp("/projects/1");
    expect(await within(await screen.findByRole("region", { name: "Flows" })).findByText("No flows yet.")).toBeInTheDocument();
  });
});
