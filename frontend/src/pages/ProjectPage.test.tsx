import { screen } from "@testing-library/react";
import { fakeApi, apiError } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { project } from "@/test/data";
import { signedIn } from "@/test/session";

describe("project page shell (AD-96)", () => {
  it("shows an empty project page", async () => {
    fakeApi({ ...signedIn, "GET /api/projects/1": project(), "GET /api/projects/1/agents": [] });
    renderApp("/projects/1");
    expect(await screen.findByRole("heading", { name: "Shop app" })).toBeInTheDocument();
    expect(screen.getByText("Nothing here yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "AgentDesk" })).toBeInTheDocument();
  });

  it("shows the API's message when the project is missing", async () => {
    fakeApi({ ...signedIn, "GET /api/projects/9/agents": [], "GET /api/projects/9": () => { throw apiError(404, "Project 9 was not found."); } });
    renderApp("/projects/9");
    expect(await screen.findByRole("alert")).toHaveTextContent("Project 9 was not found.");
  });
});
