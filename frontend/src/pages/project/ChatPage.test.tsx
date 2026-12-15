import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Message } from "@/lib/types";
import { vi } from "vitest";

function setup(stored: Message[], extra: Record<string, unknown> = {}) {
  const list = stored.slice(); // oldest first
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "pm", name: "Product manager", colour: "#ffccdd" })],
    "GET /api/projects/1/messages": (_: unknown, url: URL) => {
      const before = Number(url.searchParams.get("before") ?? Infinity);
      const limit = Number(url.searchParams.get("limit"));
      const older = list.filter((m) => m.id < before).reverse();
      const items = older.slice(0, limit);
      return { items, next_cursor: older.length > limit ? items.at(-1)!.id : null };
    },
    "POST /api/projects/1/messages": (body: { content: string }) => {
      const m = message({ id: list.length + 1, content: body.content });
      list.push(m);
      return m;
    },
    ...extra,
  });
  return { ...api, list };
}

describe("chat thread (AD-7)", () => {
  it("shows stored messages oldest first, with the agent's handle and colour", async () => {
    setup([
      message({ id: 1, content: "@pm plan the login page" }),
      message({ id: 2, sender_type: "agent", agent_id: 1, content: "Here is the plan." }),
    ]);
    renderApp("/projects/1");
    const items = await screen.findAllByRole("listitem", { name: /Message/ });
    expect(items.map((i) => i.getAttribute("aria-label"))).toEqual(["Message 1", "Message 2"]);
    expect(within(items[0]).getByText("You")).toBeInTheDocument();
    const badge = within(items[1]).getByText("@pm");
    expect(badge).toHaveStyle({ backgroundColor: "#ffccdd" });
    expect(within(items[1]).getByText("Product manager")).toBeInTheDocument();
  });

  it("sends a message with Enter and keeps it after a reload", async () => {
    const { calls } = setup([]);
    const first = renderApp("/projects/1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Message"), "@pm hello{Enter}");
    expect(await screen.findByText("@pm hello")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ content: "@pm hello", task_id: null });
    expect(screen.getByLabelText("Message")).toHaveValue("");

    first.unmount(); // a reload: new page, new cache, same server
    renderApp("/projects/1");
    expect(await screen.findByText("@pm hello")).toBeInTheDocument();
  });

  it("adds a line with Shift+Enter instead of sending", async () => {
    const { calls } = setup([]);
    renderApp("/projects/1");
    const user = userEvent.setup();
    const box = await screen.findByLabelText("Message");
    await user.type(box, "line one{Shift>}{Enter}{/Shift}line two");
    expect(box).toHaveValue("line one\nline two");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("loads older messages on request", async () => {
    const many = Array.from({ length: 55 }, (_, i) => message({ id: i + 1, content: `note ${i + 1}` }));
    setup(many);
    renderApp("/projects/1");
    expect(await screen.findByText("note 55")).toBeInTheDocument();
    expect(screen.queryByText("note 1")).not.toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Show older messages" }));
    expect(await screen.findByText("note 1")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show older messages" })).not.toBeInTheDocument();
  });
});

describe("chat thread in current Chrome", () => {
  // Current Chrome returns a Promise from scrollIntoView. The scroll effect must not hand that back
  // to React as its clean-up, or the page crashes on the next message ("destroy is not a function").
  afterEach(() => vi.restoreAllMocks());

  it("keeps working when scrollIntoView returns a Promise", async () => {
    const scroll = vi.fn(() => Promise.resolve());
    vi.spyOn(console, "error").mockImplementation(() => {});
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { value: scroll, configurable: true, writable: true });
    try {
      setup([message({ id: 1, content: "@pm plan the login page" })]);
      renderApp("/projects/1");
      const user = userEvent.setup();
      await user.type(await screen.findByLabelText("Message"), "@pm hello{Enter}");
      expect(await screen.findByText("@pm hello")).toBeInTheDocument();
      expect(screen.queryByText("Unexpected Application Error!")).not.toBeInTheDocument();
      expect(scroll).toHaveBeenCalled();
    } finally {
      delete (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    }
  });
});
