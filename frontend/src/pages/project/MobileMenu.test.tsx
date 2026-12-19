import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project } from "@/test/data";
import { signedIn } from "@/test/session";

describe("project menu on a phone (AD-64)", () => {
  function setup() {
    fakeApi({
      ...signedIn,
      "GET /api/projects/1": project(),
      "GET /api/projects/1/agents": [agent({ id: 1, handle: "ceo", name: "CEO" })],
      "GET /api/projects/1/messages": { items: [], next_cursor: null },
      "GET /api/projects/1/flows": [],
      "GET /api/projects/1/tasks": [],
    });
    renderApp("/projects/1");
  }

  it("opens the sections, team and flows as a menu, and closes it when you pick a section", async () => {
    setup();
    expect(screen.queryByRole("dialog", { name: "Project menu" })).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Open project menu" }));
    const menu = screen.getByRole("dialog", { name: "Project menu" });
    expect(within(menu).getByRole("region", { name: "Team" })).toHaveTextContent("@ceo");
    expect(within(menu).getByRole("region", { name: "Flows" })).toBeInTheDocument();

    await userEvent.click(within(menu).getByRole("link", { name: "Board" }));
    expect(screen.queryByRole("dialog", { name: "Project menu" })).not.toBeInTheDocument();
    const sections = screen.getByRole("navigation", { name: "Project sections" });
    expect(within(sections).getByRole("link", { name: "Board" })).toHaveAttribute("aria-current", "page");
  });

  it("closes with its close button", async () => {
    setup();
    await userEvent.click(await screen.findByRole("button", { name: "Open project menu" }));
    const menu = screen.getByRole("dialog", { name: "Project menu" });
    await userEvent.click(within(menu).getByRole("button", { name: "Close project menu" }));
    expect(screen.queryByRole("dialog", { name: "Project menu" })).not.toBeInTheDocument();
  });
});
