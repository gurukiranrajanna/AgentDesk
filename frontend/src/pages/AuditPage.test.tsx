import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import type { DirectoryAgent, Summon, SummonPage } from "@/lib/types";

const signedIn = { "GET /api/auth/status": { setup_needed: false, signed_in: true } };

function summon(over: Partial<Summon> = {}): Summon {
  return {
    id: 1,
    created_at: "2026-12-18T09:30:00",
    outcome: "ran",
    reason: "",
    source_project_id: 1,
    source_project_name: "Shop",
    target_project_id: 2,
    target_project_name: "Legal",
    agent_id: 20,
    agent_mention: "@legal/counsel",
    by_user: "sam@example.com",
    by_agent: "",
    message_id: 7,
    run_id: 9,
    ...over,
  };
}

const agents: DirectoryAgent[] = [
  { id: 20, name: "Counsel", handle: "counsel", colour: "#224466", project_id: 2, project_name: "Legal", mention: "@legal/counsel" },
  { id: 10, name: "PM", handle: "pm", colour: "#446688", project_id: 1, project_name: "Shop", mention: "@shop/pm" },
];

function page(items: Summon[], next: number | null = null, timezone = "UTC"): SummonPage {
  return { items, next_before_id: next, timezone };
}

function routes(log: (url: URL) => SummonPage) {
  return {
    ...signedIn,
    "GET /api/projects": [
      { id: 1, name: "Shop", description: "", llm_key_id: null, created_at: "2026-12-01T00:00:00Z" },
      { id: 2, name: "Legal", description: "", llm_key_id: null, created_at: "2026-12-01T00:00:00Z" },
    ],
    "GET /api/agents": agents,
    "GET /api/audit/summons": (_: unknown, url: URL) => log(url),
  };
}

describe("audit log page (AD-111)", () => {
  it("is linked from the rail", async () => {
    fakeApi(routes(() => page([])));
    renderApp("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Audit log" }));
    expect(await screen.findByRole("heading", { name: "Audit log" })).toBeInTheDocument();
  });

  it("shows a summon with who asked, its source and its target", async () => {
    fakeApi(routes(() => page([summon()])));
    renderApp("/audit");
    const row = within(await screen.findByRole("list", { name: "Summons" })).getAllByRole("listitem")[0];
    expect(row).toHaveTextContent("sam@example.com summoned @legal/counsel from Legal into Shop");
    expect(within(row).getByText("Ran")).toBeInTheDocument();
    expect(within(row).getByText(/Dec 18, 2026|18 Dec 2026/)).toBeInTheDocument();
  });

  it("names the agent that handed off, and shows why a summon was refused", async () => {
    const reason = "Only owners and admins can summon agents from Legal, so @legal/counsel didn't run.";
    fakeApi(routes(() => page([summon({ outcome: "refused", reason, by_agent: "@pm", run_id: null })])));
    renderApp("/audit");
    const row = within(await screen.findByRole("list", { name: "Summons" })).getAllByRole("listitem")[0];
    expect(row).toHaveTextContent("@pm (for sam@example.com) summoned @legal/counsel");
    expect(within(row).getByText("Refused")).toBeInTheDocument();
    expect(within(row).getByText(reason)).toBeInTheDocument();
  });

  it("sends each filter to the API", async () => {
    const api = fakeApi(routes(() => page([summon()])));
    renderApp("/audit");
    const user = userEvent.setup();
    await screen.findByRole("list", { name: "Summons" });
    await user.selectOptions(screen.getByLabelText("Project"), "Shop");
    await user.selectOptions(screen.getByLabelText("Agent"), "@legal/counsel");
    await user.selectOptions(screen.getByLabelText("Outcome"), "Refused");
    await user.type(screen.getByLabelText("From"), "2026-12-01");
    await user.type(screen.getByLabelText("To"), "2026-12-18");
    const last = api.calls.filter((c) => c.path.startsWith("/api/audit/summons")).at(-1)!;
    const q = new URL(last.path, "http://x").searchParams;
    expect(Object.fromEntries(q)).toEqual({
      project_id: "1",
      agent_id: "20",
      outcome: "refused",
      from: "2026-12-01",
      to: "2026-12-18",
    });
  });

  it("groups the agent choices by project", async () => {
    fakeApi(routes(() => page([])));
    renderApp("/audit");
    const select = await screen.findByLabelText("Agent");
    expect(await within(select).findByRole("group", { name: "Legal" })).toBeInTheDocument();
    expect(within(select).getByRole("group", { name: "Shop" })).toHaveTextContent("@shop/pm");
  });

  it("clears the filters", async () => {
    const api = fakeApi(routes(() => page([])));
    renderApp("/audit");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Outcome"), "Ran");
    await user.click(await screen.findByRole("button", { name: "Clear filters" }));
    expect(screen.getByLabelText("Outcome")).toHaveValue("");
    expect(api.calls.at(-1)!.path).toBe("/api/audit/summons");
  });

  it("refuses a backwards date range without asking the API", async () => {
    const api = fakeApi(routes(() => page([])));
    renderApp("/audit");
    const user = userEvent.setup();
    await screen.findByText("No summons yet");
    await user.type(screen.getByLabelText("From"), "2026-12-18");
    await user.type(screen.getByLabelText("To"), "2026-12-01");
    expect(screen.getByText("Pick a day on or after the From day.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.path.includes("to=2026-12-01"))).toBe(false);
  });

  it("loads older entries a page at a time", async () => {
    fakeApi(
      routes((url) =>
        url.searchParams.get("before_id") === "5" ? page([summon({ id: 4, agent_mention: "@legal/old" })]) : page([summon({ id: 5 })], 5),
      ),
    );
    renderApp("/audit");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Show older" }));
    expect(await screen.findByText("@legal/old")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Summons" })).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Show older" })).not.toBeInTheDocument();
  });

  it("shows times in the owner's time zone", async () => {
    fakeApi(routes(() => page([summon({ created_at: "2026-12-18T20:00:00" })], null, "Asia/Kolkata")));
    renderApp("/audit");
    expect(await screen.findByText(/Times are in Asia\/Kolkata/)).toBeInTheDocument();
    expect(screen.getByText(/Dec 19, 2026|19 Dec 2026/)).toBeInTheDocument();
  });

  it("says when nothing matches the filters", async () => {
    fakeApi(routes(() => page([])));
    renderApp("/audit");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Outcome"), "Refused");
    expect(await screen.findByText("Nothing matches these filters")).toBeInTheDocument();
  });
});
