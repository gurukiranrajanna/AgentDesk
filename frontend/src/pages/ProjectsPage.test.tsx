import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { project } from "@/test/data";
import { signedIn } from "@/test/session";

describe("project list (AD-98)", () => {
  it("creates a project and opens it", async () => {
    let list = [project({ id: 1, name: "Shop app" })];
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects": () => list,
      "POST /api/projects": (body: { name: string }) => {
        const p = project({ id: 2, name: body.name });
        list = [...list, p];
        return p;
      },
      "GET /api/projects/2": () => list[1],
    });
    renderApp("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New project"), "  Blog  ");
    await user.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByRole("heading", { name: "Blog" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ name: "Blog" });
  });

  it("renames a project", async () => {
    let list = [project({ id: 1, name: "Shop app" })];
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects": () => list,
      "PATCH /api/projects/1": (body: { name: string }) => {
        list = [project({ id: 1, name: body.name })];
        return list[0];
      },
    });
    renderApp("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Rename Shop app" }));
    const box = screen.getByLabelText("New name for Shop app");
    await user.clear(box);
    await user.type(box, "Shop app v2");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("link", { name: /Shop app v2/ })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ name: "Shop app v2" });
  });

  it("asks before deleting, then removes the project", async () => {
    let list = [project({ id: 1, name: "Shop app" }), project({ id: 2, name: "Blog" })];
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/projects": () => list,
      "DELETE /api/projects/2": () => {
        list = list.filter((p) => p.id !== 2);
        return undefined;
      },
    });
    renderApp("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Delete Blog" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    const confirm = screen.getByRole("group", { name: "Delete Blog?" });
    await user.click(within(confirm).getByRole("button", { name: "Delete" }));
    await screen.findByRole("link", { name: /Shop app/ });
    expect(screen.queryByRole("link", { name: /Blog/ })).not.toBeInTheDocument();
  });

  it("keeps the project when you choose Keep", async () => {
    fakeApi({ ...signedIn, "GET /api/projects": [project({ name: "Blog" })] });
    renderApp("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Delete Blog" }));
    await user.click(screen.getByRole("button", { name: "Keep" }));
    expect(screen.getByRole("button", { name: "Delete Blog" })).toBeInTheDocument();
  });

  it("shows the API's message for a bad name next to the field", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects": [],
      "POST /api/projects": () => {
        throw apiError(422, "Some fields are missing or have the wrong type.", [
          { field: "body.name", message: "String should have at most 120 characters" },
        ]);
      },
    });
    renderApp("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New project"), "x");
    await user.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("at most 120 characters");
    expect(screen.getByLabelText("New project")).toHaveAttribute("aria-invalid", "true");
  });
});
