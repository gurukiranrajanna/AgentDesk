import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import type { CurrentWorkspace, Invite } from "@/lib/types";

const signedIn = { "GET /api/auth/status": { setup_needed: false, signed_in: true } };

function workspace(role: CurrentWorkspace["role"], permissions: string[]): CurrentWorkspace {
  return {
    id: 1,
    name: "Acme",
    role,
    permissions,
    members: [
      { user_id: 1, email: "me@example.com", role },
      { user_id: 2, email: "sam@example.com", role: "member" },
    ],
  };
}
const owner = workspace("owner", ["approve", "manage_workspace", "change_roles"]);
const admin = workspace("admin", ["approve", "manage_workspace"]);
const member = workspace("member", []);

function invite(over: Partial<Invite> = {}): Invite {
  return {
    id: 5,
    email: "friend@example.com",
    role: "member",
    status: "valid",
    created_at: "2026-12-18T10:00:00Z",
    expires_at: "2026-12-25T10:00:00Z",
    invited_by: "me@example.com",
    accepted_at: null,
    revoked_at: null,
    ...over,
  };
}

function routes(ws: CurrentWorkspace, invites: Invite[] = [], extra: Record<string, unknown> = {}) {
  return {
    ...signedIn,
    "GET /api/auth/me": { id: 1, email: "me@example.com" },
    "GET /api/workspace": ws,
    "GET /api/workspace/invites": invites,
    ...extra,
  };
}

describe("workspace members and invites (AD-110)", () => {
  it("is linked from the rail", async () => {
    fakeApi(routes(owner, [], { "GET /api/projects": [] }));
    renderApp("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Team" }));
    expect(await screen.findByRole("heading", { name: "Acme" })).toBeInTheDocument();
  });

  it("sends an invite, shows its link once, and lists it as pending", async () => {
    let sent: Invite[] = [];
    const { calls } = fakeApi(
      routes(owner, [], {
        "GET /api/workspace/invites": () => sent,
        "POST /api/workspace/invites": (body: { email: string; role: string }) => {
          sent = [invite({ email: body.email, role: body.role as Invite["role"] })];
          return { id: 5, email: body.email, role: body.role, expires_at: "2026-12-25T10:00:00Z", token: "tok123" };
        },
      }),
    );
    renderApp("/workspace");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email to invite"), "friend@example.com");
    await user.selectOptions(screen.getByLabelText("Role"), "admin");
    await user.click(screen.getByRole("button", { name: "Invite" }));

    expect(await screen.findByLabelText("Invite link")).toHaveValue(`${window.location.origin}/invite/tok123`);
    const row = await screen.findByRole("listitem", { name: "Invite to friend@example.com" });
    expect(within(row).getByText("Pending")).toBeInTheDocument();
    expect(within(row).getByText("Admin")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path === "/api/workspace/invites")?.body).toEqual({
      email: "friend@example.com",
      role: "admin",
    });

    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByLabelText("Invite link")).not.toBeInTheDocument();
  });

  it("revokes a pending invite", async () => {
    let list = [invite()];
    const { calls } = fakeApi(
      routes(admin, [], {
        "GET /api/workspace/invites": () => list,
        "DELETE /api/workspace/invites/5": () => {
          list = [invite({ status: "revoked", revoked_at: "2026-12-18T11:00:00Z" })];
          return list[0];
        },
      }),
    );
    renderApp("/workspace");
    const user = userEvent.setup();
    const row = await screen.findByRole("listitem", { name: "Invite to friend@example.com" });
    await user.click(within(row).getByRole("button", { name: "Revoke" }));
    expect(await within(row).findByText("Revoked")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Revoke" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE" && c.path === "/api/workspace/invites/5")).toBe(true);
  });

  it("offers no revoke for used or expired invites", async () => {
    fakeApi(
      routes(owner, [
        invite({ id: 6, email: "a@example.com", status: "accepted", accepted_at: "2026-12-19T10:00:00Z" }),
        invite({ id: 7, email: "b@example.com", status: "expired" }),
      ]),
    );
    renderApp("/workspace");
    expect(await screen.findByText("Accepted")).toBeInTheDocument();
    expect(screen.getByText("Expired")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Revoke" })).not.toBeInTheDocument();
  });

  it("lets an owner change a member's role", async () => {
    const { calls } = fakeApi(
      routes(owner, [], {
        "PATCH /api/workspace/members/2": (body: { role: string }) => ({
          ...owner,
          members: [owner.members[0], { ...owner.members[1], role: body.role }],
        }),
      }),
    );
    renderApp("/workspace");
    const user = userEvent.setup();
    const select = await screen.findByLabelText("Role for sam@example.com");
    await user.selectOptions(select, "admin");
    expect(await screen.findByLabelText("Role for sam@example.com")).toHaveValue("admin");
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ role: "admin" });
  });

  it("shows why a role change was refused", async () => {
    fakeApi(
      routes(owner, [], {
        "PATCH /api/workspace/members/1": () => {
          throw apiError(409, "A workspace needs at least one owner. Make someone else an owner first.");
        },
      }),
    );
    renderApp("/workspace");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Role for me@example.com"), "member");
    expect(await screen.findByRole("alert")).toHaveTextContent("at least one owner");
  });

  it("removes a member after asking", async () => {
    let ws = owner;
    const { calls } = fakeApi(
      routes(owner, [], {
        "GET /api/workspace": () => ws,
        "DELETE /api/workspace/members/2": () => {
          ws = { ...owner, members: [owner.members[0]] };
          return undefined;
        },
      }),
    );
    renderApp("/workspace");
    const user = userEvent.setup();
    const row = await screen.findByRole("listitem", { name: "sam@example.com" });
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    await user.click(within(screen.getByRole("group", { name: "Remove sam@example.com?" })).getByRole("button", { name: "Remove" }));
    await screen.findByRole("listitem", { name: "me@example.com" });
    expect(await screen.findByText("(you)")).toBeInTheDocument();
    expect(screen.queryByRole("listitem", { name: "sam@example.com" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE" && c.path === "/api/workspace/members/2")).toBe(true);
  });

  it("lets an admin invite and remove but not change roles", async () => {
    fakeApi(routes(admin));
    renderApp("/workspace");
    expect(await screen.findByLabelText("Email to invite")).toBeInTheDocument();
    expect(screen.queryByLabelText("Role for sam@example.com")).not.toBeInTheDocument();
    const row = screen.getByRole("listitem", { name: "sam@example.com" });
    expect(within(row).getByRole("button", { name: "Remove" })).toBeInTheDocument();
  });

  it("shows a member the people but no invites or controls", async () => {
    const { calls } = fakeApi(routes(member));
    renderApp("/workspace");
    expect(await screen.findByRole("listitem", { name: "sam@example.com" })).toBeInTheDocument();
    expect(screen.queryByText("Invites")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Rename" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/workspace/invites")).toBe(false);
  });

  it("renames the workspace", async () => {
    const { calls } = fakeApi(
      routes(owner, [], { "PATCH /api/workspace": (body: { name: string }) => ({ ...owner, name: body.name }) }),
    );
    renderApp("/workspace");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Rename" }));
    const input = screen.getByLabelText("Workspace name");
    await user.clear(input);
    await user.type(input, "Acme Labs");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("heading", { name: "Acme Labs" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH" && c.path === "/api/workspace")?.body).toEqual({ name: "Acme Labs" });
  });
});
