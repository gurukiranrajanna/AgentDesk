import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { project } from "@/test/data";

const signedOut = { "GET /api/auth/status": { setup_needed: false, signed_in: false } };

async function fill(email: string, password: string) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Email"), email);
  await user.type(screen.getByLabelText("Password"), password);
  return user;
}

describe("login page (AD-97)", () => {
  it("sends a signed-out visitor to the login page", async () => {
    fakeApi(signedOut);
    renderApp("/");
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows the error for a wrong password and stays on the page", async () => {
    fakeApi({
      ...signedOut,
      "POST /api/auth/login": () => {
        throw apiError(401, "That email and password don't match.");
      },
    });
    renderApp("/login");
    const user = await fill("me@example.com", "wrong-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That email and password don't match.");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("opens the project list after the right password", async () => {
    const { calls } = fakeApi({
      ...signedOut,
      "POST /api/auth/login": { id: 1, email: "me@example.com" },
      "GET /api/projects": [project({ name: "Shop app" })],
    });
    renderApp("/login");
    const user = await fill("me@example.com", "right-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Projects" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /Shop app/ })).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/api/auth/login")?.body).toEqual({
      email: "me@example.com",
      password: "right-password",
    });
  });

  it("offers to create the owner account on first run", async () => {
    const { calls } = fakeApi({
      "GET /api/auth/status": { setup_needed: true, signed_in: false },
      "POST /api/auth/setup": { id: 1, email: "me@example.com" },
      "GET /api/projects": [],
    });
    renderApp("/login");
    const user = await fill("me@example.com", "a-long-password");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/api/auth/setup")).toBe(true);
  });

  it("signs out and goes back to the login page", async () => {
    const { calls } = fakeApi({
      "GET /api/auth/status": { setup_needed: false, signed_in: true },
      "GET /api/projects": [],
      "POST /api/auth/logout": undefined,
    });
    renderApp("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/auth/logout")).toBe(true);
  });

  it("goes to the login page when a request answers 401", async () => {
    fakeApi({
      "GET /api/auth/status": { setup_needed: false, signed_in: true },
      "GET /api/projects": () => {
        throw apiError(401, "Sign in first.");
      },
    });
    renderApp("/");
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });
});
