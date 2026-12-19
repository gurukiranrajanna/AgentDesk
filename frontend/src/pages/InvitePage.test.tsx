import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";

const signedOut = { "GET /api/auth/status": { setup_needed: false, signed_in: false, signup: "invite" } };
const signedIn = { "GET /api/auth/status": { setup_needed: false, signed_in: true, signup: "invite" } };
const invite = (status = "valid", role = "member") => ({
  "GET /api/invites/tok123": { workspace_name: "Acme", email: "friend@example.com", role, status },
});

describe("invite link (AD-109)", () => {
  it("makes an account with the invite's email and opens the workspace", async () => {
    const { calls } = fakeApi({
      ...signedOut,
      ...invite(),
      "POST /api/auth/signup": { id: 2, email: "friend@example.com" },
      "GET /api/projects": [],
    });
    renderApp("/invite/tok123");
    expect(await screen.findByText(/Acme/)).toBeInTheDocument();
    expect(screen.getByText(/as a member/)).toBeInTheDocument();
    const email = screen.getByLabelText("Email");
    expect(email).toHaveValue("friend@example.com");
    expect(email).toHaveAttribute("readonly");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Password"), "a-long-password");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/auth/signup")?.body).toEqual({
      email: "friend@example.com",
      password: "a-long-password",
      invite_token: "tok123",
    });
  });

  it("shows why sign-up failed and offers to sign in instead", async () => {
    fakeApi({
      ...signedOut,
      ...invite(),
      "POST /api/auth/signup": () => {
        throw apiError(409, "An account with this email already exists. Sign in instead.");
      },
    });
    renderApp("/invite/tok123");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Password"), "a-long-password");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already exists");
    await user.click(screen.getByRole("link", { name: "Sign in to join" }));
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("comes back to the invite after signing in", async () => {
    let signedInNow = false;
    fakeApi({
      "GET /api/auth/status": () => ({ setup_needed: false, signed_in: signedInNow, signup: "invite" }),
      ...invite(),
      "POST /api/auth/login": () => {
        signedInNow = true;
        return { id: 2, email: "friend@example.com" };
      },
    });
    renderApp("/invite/tok123");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Sign in to join" }));
    await user.type(await screen.findByLabelText("Email"), "friend@example.com");
    await user.type(screen.getByLabelText("Password"), "right-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    // Signing in refetches the session, moves back to the invite and loads it again: give slow CI time.
    expect(await screen.findByRole("button", { name: "Join Acme" }, { timeout: 5000 })).toBeInTheDocument();
  });

  it("lets a signed-in person join and opens the workspace", async () => {
    const { calls } = fakeApi({
      ...signedIn,
      ...invite("valid", "admin"),
      "POST /api/invites/accept": { id: 7, name: "Acme", role: "admin", current: true },
      "GET /api/projects": [],
      "GET /api/approvals?status=pending": [],
    });
    renderApp("/invite/tok123");
    expect(await screen.findByText(/as an admin/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Join Acme" }));
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/invites/accept")?.body).toEqual({ token: "tok123" });
  });

  it("shows the reason when joining is refused", async () => {
    fakeApi({
      ...signedIn,
      ...invite(),
      "POST /api/invites/accept": () => {
        throw apiError(409, "This invite is for another email address.");
      },
    });
    renderApp("/invite/tok123");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Join Acme" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("another email address");
  });

  it.each([
    ["expired", "has expired"],
    ["revoked", "was cancelled"],
    ["accepted", "already been used"],
  ])("explains an invite that is %s and offers no form", async (state, text) => {
    fakeApi({ ...signedOut, ...invite(state) });
    renderApp("/invite/tok123");
    expect(await screen.findByText(new RegExp(text))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create account" })).not.toBeInTheDocument();
  });

  it("says so when the link is wrong", async () => {
    fakeApi({
      ...signedOut,
      "GET /api/invites/nope": () => {
        throw apiError(404, "Invite with that token not found.");
      },
    });
    renderApp("/invite/nope");
    expect(await screen.findByText(/doesn't work/)).toBeInTheDocument();
  });
});

describe("sign-up page (AD-109)", () => {
  it("makes an account with its own workspace when sign-up is open", async () => {
    const { calls } = fakeApi({
      "GET /api/auth/status": { setup_needed: false, signed_in: false, signup: "open" },
      "POST /api/auth/signup": { id: 3, email: "new@example.com" },
      "GET /api/projects": [],
    });
    renderApp("/login");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Create an account" }));
    await user.type(await screen.findByLabelText("Email"), "new@example.com");
    await user.type(screen.getByLabelText("Password"), "a-long-password");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/auth/signup")?.body).toEqual({
      email: "new@example.com",
      password: "a-long-password",
      invite_token: null,
    });
  });

  it("says accounts are by invite when sign-up is closed", async () => {
    fakeApi(signedOut);
    renderApp("/signup");
    expect(await screen.findByText(/by invite/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create account" })).not.toBeInTheDocument();
  });

  it("hides the sign-up link on the login page when sign-up is closed", async () => {
    fakeApi(signedOut);
    renderApp("/login");
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Create an account" })).not.toBeInTheDocument();
  });
});
