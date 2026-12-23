import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Agent } from "@/lib/types";

function setup(initial: Agent[], extra: Record<string, unknown> = {}) {
  let list = initial;
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": () => list,
    "POST /api/projects/1/agents": (body: Agent) => {
      const a = agent({ ...body, id: 10 });
      list = [...list, a];
      return a;
    },
    ...extra,
  });
  return { ...api, setList: (l: Agent[]) => (list = l) };
}

describe("agent list and editor (AD-99)", () => {
  it("lists agents with their handle", async () => {
    setup([agent({ name: "Product manager", handle: "pm" })]);
    renderApp("/projects/1/agents");
    expect(await screen.findByRole("button", { name: "Edit Product manager" })).toHaveTextContent("@pm");
  });

  it("adds an agent", async () => {
    const { calls } = setup([]);
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New agent" }));
    await user.type(screen.getByLabelText("Name"), "Designer");
    await user.type(screen.getByLabelText("Handle"), "design");
    await user.type(screen.getByLabelText("Instructions"), "You design screens.");
    await user.click(screen.getByRole("button", { name: "Add agent" }));
    expect(await screen.findByRole("button", { name: "Edit Designer" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "Designer",
      handle: "design",
      colour: "#DDE8FB",
      system_prompt: "You design screens.",
    });
  });

  it("shows a duplicate handle error next to the handle field", async () => {
    setup([agent({ name: "Product manager", handle: "pm" })], {
      "POST /api/projects/1/agents": () => {
        throw apiError(409, "Another agent in this project already uses @pm.", [
          { field: "handle", message: "This handle is already taken in this project." },
        ]);
      },
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New agent" }));
    await user.type(screen.getByLabelText("Name"), "Another PM");
    await user.type(screen.getByLabelText("Handle"), "pm");
    await user.click(screen.getByRole("button", { name: "Add agent" }));
    const handle = screen.getByLabelText("Handle");
    expect(await screen.findByText("This handle is already taken in this project.")).toHaveAttribute("id", "agent-handle-error");
    expect(handle).toHaveAttribute("aria-invalid", "true");
    expect(handle).toHaveAttribute("aria-describedby", "agent-handle-error");
  });

  it("edits an agent's instructions", async () => {
    const { calls, setList } = setup([agent({ id: 3, name: "Developer", handle: "dev", system_prompt: "Old" })], {
      "PATCH /api/projects/1/agents/3": (body: Partial<Agent>) => {
        const a = agent({ id: 3, name: "Developer", handle: "dev", ...body });
        setList([a]);
        return a;
      },
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit Developer" }));
    const box = screen.getByLabelText("Instructions");
    await user.clear(box);
    await user.type(box, "Write tests first.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("button", { name: "New agent" });
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ system_prompt: "Write tests first." });
  });

  it("asks before removing an agent", async () => {
    const { calls, setList } = setup([agent({ id: 3, name: "Developer", handle: "dev" })], {
      "DELETE /api/projects/1/agents/3": () => {
        setList([]);
        return undefined;
      },
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit Developer" }));
    await user.click(screen.getByRole("button", { name: "Remove agent" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("No agents yet")).toBeInTheDocument();
  });
});

describe("starter team button (AD-100)", () => {
  it("adds the starter team in one click and lists it", async () => {
    const team = ["ceo", "cto", "se1", "tester", "scrum"].map((h, i) => agent({ id: 20 + i, handle: h, name: h.toUpperCase() }));
    const { calls, setList } = setup([], {
      "POST /api/projects/1/agents/starter/software-team": () => {
        setList(team);
        return team;
      },
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add starter team" }));
    expect(await screen.findByRole("button", { name: "Edit SCRUM" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Added @ceo, @cto, @se1, @tester, @scrum.");
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("adds what is missing when part of the team is there, with no tooltip", async () => {
    const { calls } = setup([agent({ handle: "ceo", name: "CEO" })], { "POST /api/projects/1/agents/starter/software-team": [] });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    const button = await screen.findByRole("button", { name: "Add starter team" });
    await user.hover(button);
    expect(screen.queryByRole("tooltip", { hidden: true })).not.toBeInTheDocument();
    await user.click(button);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
    expect(screen.queryByText(/already here/)).not.toBeInTheDocument();
  });
});

describe("starter team tooltip (AD-154)", () => {
  const team = () => ["ceo", "cto", "se1", "tester", "scrum"].map((h, i) => agent({ id: 20 + i, handle: h, name: h.toUpperCase() }));

  it("shows the tooltip on hover and on keyboard focus, with no text beside the button", async () => {
    const { calls } = setup(team());
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    const button = await screen.findByRole("button", { name: "Add starter team" });
    await screen.findByRole("button", { name: "Edit SCRUM" });
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();

    await user.hover(button);
    expect(screen.getByRole("tooltip")).toHaveTextContent("The starter team is already here");
    await user.unhover(button);
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

    await user.tab();
    while (document.activeElement !== button) await user.tab();
    expect(screen.getByRole("tooltip")).toHaveTextContent("The starter team is already here");
    expect(button).toHaveAccessibleDescription("The starter team is already here");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

    await user.click(button);
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });
});
