import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { artifact, project } from "@/test/data";
import { signedIn } from "@/test/session";

const base = { ...signedIn, "GET /api/projects/1": project(), "GET /api/projects/1/agents": [] };

describe("artifact list (AD-105)", () => {
  it("lists artifacts with their state", async () => {
    fakeApi({
      ...base,
      "GET /api/projects/1/artifacts": [
        artifact({ id: 1, title: "Login spec", state: "approved", current_version_number: 3 }),
        artifact({ id: 2, title: "auth.py", kind: "code", state: "draft" }),
        artifact({ id: 3, title: "Test plan", state: "reviewed" }),
      ],
    });
    renderApp("/projects/1/artifacts");
    const spec = await screen.findByRole("listitem", { name: "Login spec" });
    expect(spec).toHaveTextContent("Approved");
    expect(spec).toHaveTextContent("Document · version 3");
    expect(screen.getByRole("listitem", { name: "auth.py" })).toHaveTextContent("Code");
    expect(screen.getByRole("listitem", { name: "auth.py" })).toHaveTextContent("Draft");
    expect(screen.getByRole("listitem", { name: "Test plan" })).toHaveTextContent("Reviewed");
    expect(within(spec).getByRole("link")).toHaveAttribute("href", "/projects/1/artifacts/1");
  });

  it("filters by state", async () => {
    fakeApi({
      ...base,
      "GET /api/projects/1/artifacts": [artifact({ id: 1, title: "Login spec", state: "approved" }), artifact({ id: 2, title: "Draft notes" })],
    });
    renderApp("/projects/1/artifacts");
    await screen.findByRole("listitem", { name: "Login spec" });
    await userEvent.setup().selectOptions(screen.getByRole("combobox"), "approved");
    expect(screen.queryByRole("listitem", { name: "Draft notes" })).not.toBeInTheDocument();
    expect(screen.getByRole("listitem", { name: "Login spec" })).toBeInTheDocument();
  });

  it("says when there are none, and is a tab on the project", async () => {
    fakeApi({ ...base, "GET /api/projects/1/messages": { items: [], next_cursor: null }, "GET /api/projects/1/artifacts": [] });
    renderApp("/projects/1");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Artifacts" }));
    expect(await screen.findByText("No artifacts yet")).toBeInTheDocument();
  });
});
