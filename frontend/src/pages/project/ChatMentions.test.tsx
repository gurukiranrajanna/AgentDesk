import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import { mentionAt, mentionOptions } from "./ChatPage";
import type { DirectoryAgent } from "@/lib/types";

const agents = [agent({ id: 1, handle: "pm", name: "Product manager", colour: "#ffccdd" })];
const directory: DirectoryAgent[] = [
  { id: 1, name: "Product manager", handle: "pm", colour: "#ffccdd", project_id: 1, project_name: "Shop", mention: "@shop/pm" },
  { id: 20, name: "Counsel", handle: "counsel", colour: "#224466", project_id: 2, project_name: "Legal", mention: "@legal/counsel" },
  { id: 30, name: "Planner", handle: "planner", colour: "#446688", project_id: 3, project_name: "Ops", mention: "@ops/planner" },
];

function setup(extra: Record<string, unknown> = {}) {
  return fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": agents,
    "GET /api/projects/1/messages": { items: [], next_cursor: null },
    "GET /api/projects/1/flows": [],
    "GET /api/agents": directory,
    ...extra,
  });
}

describe("@ mentions across projects (AD-46)", () => {
  it("reads a project/handle mention as one word", () => {
    expect(mentionAt("ask @legal/co", 13)).toEqual({ start: 4, query: "legal/co" });
  });

  it("offers this project's agents first, then others by mention, handle or project", () => {
    const others = directory.filter((a) => a.project_id !== 1);
    expect(mentionOptions(agents, [], "", others).map((o) => o.insert)).toEqual(["@pm", "@legal/counsel", "@ops/planner"]);
    expect(mentionOptions(agents, [], "p", others).map((o) => o.insert)).toEqual(["@pm", "@ops/planner"]);
    expect(mentionOptions(agents, [], "coun", others).map((o) => o.insert)).toEqual(["@legal/counsel"]);
    expect(mentionOptions(agents, [], "legal/", others).map((o) => o.insert)).toEqual(["@legal/counsel"]);
    expect(mentionOptions(agents, [], "legal/x", others)).toEqual([]);
    expect(mentionOptions(agents, [], "", others)[1].project).toBe("Legal");
  });

  it("shows the project name with each agent from elsewhere, and fills in @project/handle", async () => {
    setup();
    renderApp("/projects/1");
    const user = userEvent.setup();
    const box = await screen.findByRole("combobox", { name: "Message" });
    await screen.findByRole("region", { name: "Team" });
    await user.type(box, "@coun");
    const list = await screen.findByRole("listbox", { name: "Mention an agent or flow" });
    const [only] = within(list).getAllByRole("option");
    expect(only).toHaveTextContent("@legal/counsel");
    expect(only).toHaveTextContent("Counsel · Legal");
    await user.type(box, "{Enter}");
    expect(box).toHaveValue("@legal/counsel ");
  });

  it("doesn't list this project's own agents twice", async () => {
    setup();
    renderApp("/projects/1");
    const user = userEvent.setup();
    const box = await screen.findByRole("combobox", { name: "Message" });
    await screen.findByRole("region", { name: "Team" });
    await user.type(box, "@");
    const list = await screen.findByRole("listbox");
    await within(list).findByText("@ops/planner");
    expect(within(list).getAllByRole("option").map((o) => o.querySelector("span:nth-child(2)")?.textContent)).toEqual([
      "@pm",
      "@legal/counsel",
      "@ops/planner",
    ]);
  });

  it("asks for other projects' agents only once you type @", async () => {
    const { calls } = setup();
    renderApp("/projects/1");
    await screen.findByRole("region", { name: "Team" });
    expect(calls.some((c) => c.path.startsWith("/api/agents"))).toBe(false);
  });

  it("still offers this project's agents when the list from other projects can't load", async () => {
    setup({ "GET /api/agents": apiError(500, "Something went wrong.") });
    renderApp("/projects/1");
    const user = userEvent.setup();
    const box = await screen.findByRole("combobox", { name: "Message" });
    await screen.findByRole("region", { name: "Team" });
    await user.type(box, "@");
    const list = await screen.findByRole("listbox");
    expect(within(list).getAllByRole("option")).toHaveLength(1);
  });

  it("names a summoned agent's reply @project/handle", async () => {
    setup({
      "GET /api/projects/1/messages": {
        items: [message({ id: 5, sender_type: "agent", agent_id: 20, content: "The font licence is fine." })],
        next_cursor: null,
      },
    });
    renderApp("/projects/1");
    const reply = (await screen.findByText("The font licence is fine.")).closest("li")!;
    expect(await within(reply).findByText("@legal/counsel")).toBeInTheDocument();
    expect(within(reply).queryByText("A removed agent")).not.toBeInTheDocument();
  });
});
