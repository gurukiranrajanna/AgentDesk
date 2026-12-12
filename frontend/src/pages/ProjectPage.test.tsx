import { screen } from "@testing-library/react";
import { fakeApi, apiError } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project } from "@/test/data";
import { signedIn } from "@/test/session";

describe("project page shell (AD-96)", () => {
  it("shows the project with its sidebar and an empty chat", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [agent({ handle: "pm", name: "Product manager" })],
      "GET /api/projects/1/messages": { items: [], next_cursor: null },
    });
    renderApp("/projects/1");
    expect(await screen.findByRole("heading", { name: "Shop app" })).toBeInTheDocument();
    expect(await screen.findByText("No messages yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "AgentDesk" })).toBeInTheDocument();
    expect(await screen.findByText("@pm")).toBeInTheDocument();
  });

  it("shows the API's message when the project is missing", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/projects/9/agents": [],
      "GET /api/projects/9": () => {
        throw apiError(404, "Project 9 was not found.");
      },
    });
    renderApp("/projects/9");
    expect(await screen.findByRole("alert")).toHaveTextContent("Project 9 was not found.");
  });
});
