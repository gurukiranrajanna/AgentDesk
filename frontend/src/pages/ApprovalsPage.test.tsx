import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { approval, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Approval } from "@/lib/types";

describe("approvals list (AD-28)", () => {
  it("shows pending and recent approvals across projects, pending first", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects": [project({ id: 1, name: "Shop app" }), project({ id: 2, name: "Blog" })],
      // Out of order on purpose: the page must still put pending first.
      "GET /api/approvals": [
        approval({ id: 1, project_id: 1, description: "Delete the old branch", status: "rejected", decided_at: "2026-12-12T10:00:00",
          decided_by_email: "max@example.com", decided_via: "slack" }),
        approval({ id: 2, project_id: 2, description: "run @flow:create-issue (title: Bug)", status: "pending" }),
        approval({ id: 3, project_id: 1, description: "Approve doc \"Spec\"", status: "approved", artifact_id: 5 }),
        approval({ id: 4, project_id: 1, description: "Send the newsletter", status: "pending" }),
      ],
    });
    renderApp("/approvals");
    const items = await screen.findAllByRole("listitem");
    expect(items.map((i) => i.getAttribute("aria-label"))).toEqual([
      "run @flow:create-issue (title: Bug)",
      "Send the newsletter",
      "Delete the old branch",
      "Approve doc \"Spec\"",
    ]);
    expect(screen.getByText("2 waiting for you.")).toBeInTheDocument();
    expect(await within(items[0]).findByRole("link", { name: "Blog" })).toBeInTheDocument();
    expect(within(items[0]).getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(within(items[2]).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(within(items[3]).getByRole("link", { name: "Open the artifact" })).toHaveAttribute("href", "/projects/1/artifacts/5");
    expect(within(items[2]).getByText(/by max@example\.com in Slack/)).toBeInTheDocument(); // AD-59
  });

  it("approves and rejects from the list", async () => {
    let list: Approval[] = [
      approval({ id: 2, description: "First request" }),
      approval({ id: 3, description: "Second request" }),
    ];
    const decide = (id: number, status: Approval["status"]) => {
      list = list.map((a) => (a.id === id ? { ...a, status, decided_at: "2026-12-12T10:00:00" } : a));
      return list.find((a) => a.id === id);
    };
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects": [project()],
      "GET /api/approvals": () => list,
      "POST /api/approvals/2/approve": () => decide(2, "approved"),
      "POST /api/approvals/3/reject": () => decide(3, "rejected"),
    });
    renderApp("/approvals");
    const user = userEvent.setup();
    await user.click(within(await screen.findByRole("listitem", { name: "First request" })).getByRole("button", { name: "Approve" }));
    expect(await within(screen.getByRole("listitem", { name: "First request" })).findByText("approved")).toBeInTheDocument();
    await user.click(within(screen.getByRole("listitem", { name: "Second request" })).getByRole("button", { name: "Reject" }));
    expect(await screen.findByText("Nothing is waiting for you.")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual(["/api/approvals/2/approve", "/api/approvals/3/reject"]);
  });

  it("is linked from the top bar", async () => {
    fakeApi({ ...signedIn, "GET /api/projects": [], "GET /api/approvals": [] });
    renderApp("/");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Approvals" }));
    expect(await screen.findByText("No approvals yet")).toBeInTheDocument();
  });
});
