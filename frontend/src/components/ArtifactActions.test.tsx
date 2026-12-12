import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "@/test/render";
import { artifactApi } from "@/test/artifactApi";
import { approval } from "@/test/data";
import type { Approval } from "@/lib/types";

describe("artifact approve and reject buttons in the viewer (AD-106)", () => {
  it("approving a reviewed artifact moves it to approved", async () => {
    let pending: Approval[] = [];
    const fake = artifactApi({ state: "reviewed" }, {
      "GET /api/projects/1/approvals?status=pending": () => pending,
      "POST /api/projects/1/artifacts/1/state": (body: { state: string }) => {
        expect(body.state).toBe("approved");
        pending = [approval({ id: 4, artifact_id: 1 })];
        return { artifact: fake.current, approval_id: 4 };
      },
      "POST /api/approvals/4/approve": () => {
        pending = [];
        fake.current = { ...fake.current, state: "approved" };
        return approval({ id: 4, status: "approved" });
      },
    });
    renderApp("/projects/1/artifacts/1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Approve “Login spec”" }));
    expect(await screen.findByText("Approved")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve “Login spec”" })).not.toBeInTheDocument();
    expect(fake.calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual([
      "/api/projects/1/artifacts/1/state",
      "/api/approvals/4/approve",
    ]);
  });

  it("approves the request an agent already opened instead of opening another", async () => {
    let pending = [approval({ id: 9, artifact_id: 1, description: "Approve doc \"Login spec\" (version 2)" })];
    const fake = artifactApi({ state: "reviewed" }, {
      "GET /api/projects/1/approvals?status=pending": () => pending,
      "POST /api/approvals/9/approve": () => {
        pending = [];
        fake.current = { ...fake.current, state: "approved" };
        return approval({ id: 9, status: "approved" });
      },
    });
    renderApp("/projects/1/artifacts/1");
    const user = userEvent.setup();
    expect(await screen.findByText("Waiting for your sign-off.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve “Login spec”" }));
    expect(await screen.findByText("Approved")).toBeInTheDocument();
    expect(fake.calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual(["/api/approvals/9/approve"]);
  });

  it("rejecting declines the request and sends the artifact back to draft", async () => {
    let pending = [approval({ id: 9, artifact_id: 1 })];
    const fake = artifactApi({ state: "reviewed" }, {
      "GET /api/projects/1/approvals?status=pending": () => pending,
      "POST /api/approvals/9/reject": () => {
        pending = [];
        return approval({ id: 9, status: "rejected" });
      },
      "POST /api/projects/1/artifacts/1/state": (body: { state: "draft" }) => {
        fake.current = { ...fake.current, state: body.state };
        return { artifact: fake.current, approval_id: null };
      },
    });
    renderApp("/projects/1/artifacts/1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Reject “Login spec”" }));
    expect(await screen.findByRole("button", { name: "Mark “Login spec” reviewed" })).toBeInTheDocument();
    expect(screen.getByText("Draft")).toBeInTheDocument();
    expect(fake.calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body])).toEqual([
      ["/api/approvals/9/reject", {}],
      ["/api/projects/1/artifacts/1/state", { state: "draft" }],
    ]);
  });

  it("marks a draft reviewed", async () => {
    const fake = artifactApi({ state: "draft" }, {
      "GET /api/projects/1/approvals?status=pending": [],
      "POST /api/projects/1/artifacts/1/state": (body: { state: "reviewed" }) => {
        fake.current = { ...fake.current, state: body.state };
        return { artifact: fake.current, approval_id: null };
      },
    });
    renderApp("/projects/1/artifacts/1");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Mark “Login spec” reviewed" }));
    expect(await screen.findByRole("button", { name: "Approve “Login spec”" })).toBeInTheDocument();
  });
});
