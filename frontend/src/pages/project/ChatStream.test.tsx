import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { FakeEventSource } from "@/test/fakeEventSource";
import { renderApp } from "@/test/render";
import { agent, message, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Message } from "@/lib/types";

function setup() {
  const list: Message[] = [];
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": [agent({ id: 1, handle: "pm", name: "Product manager" })],
    "GET /api/projects/1/messages": () => ({ items: list.slice().reverse(), next_cursor: null }),
    "POST /api/projects/1/messages": (body: { content: string }) => {
      const m = message({ id: list.length + 1, content: body.content });
      list.push(m);
      return m;
    },
  });
  return { ...api, list };
}

async function send(text: string) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Message"), `${text}{Enter}`);
  await waitFor(() => expect(FakeEventSource.all.length).toBe(1));
  return FakeEventSource.last();
}

describe("streamed replies (AD-101)", () => {
  it("shows a reply as its tokens arrive, then the saved message", async () => {
    const { list } = setup();
    renderApp("/projects/1");
    const source = await send("@pm plan it");
    expect(source.url).toBe("/api/projects/1/messages/1/stream");

    act(() => source.emit("run", { run_id: 7, agent_id: 1, handle: "pm", depth: 0 }));
    expect(await screen.findByRole("listitem", { name: "Reply from @pm" })).toHaveTextContent("Thinking…");
    act(() => source.emit("token", { run_id: 7, text: "Step one, " }));
    act(() => source.emit("token", { run_id: 7, text: "step two." }));
    expect(screen.getByRole("listitem", { name: "Reply from @pm" })).toHaveTextContent("Step one, step two.");

    const reply = message({ id: 2, sender_type: "agent", agent_id: 1, content: "Step one, step two." });
    list.push(reply);
    act(() => {
      source.emit("run_done", { run_id: 7, status: "done", reply_message_id: 2, error: "" });
      source.emit("message", reply);
      source.emit("done");
    });
    expect(await screen.findByRole("listitem", { name: "Message 2" })).toHaveTextContent("Step one, step two.");
    expect(screen.queryByRole("listitem", { name: "Reply from @pm" })).not.toBeInTheDocument();
    expect(source.readyState).toBe(FakeEventSource.CLOSED);
  });

  it("keeps a failed run's error on screen until dismissed", async () => {
    setup();
    renderApp("/projects/1");
    const source = await send("@pm plan it");
    act(() => {
      source.emit("run", { run_id: 8, agent_id: 1, handle: "pm", depth: 0 });
      source.emit("run_done", { run_id: 8, status: "failed", reply_message_id: null, error: "The LLM key was refused." });
      source.emit("done");
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("The LLM key was refused.");
    await userEvent.setup().click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("stops listening and reloads the thread if the stream breaks", async () => {
    const { list, calls } = setup();
    renderApp("/projects/1");
    const source = await send("@pm plan it");
    list.push(message({ id: 2, sender_type: "agent", agent_id: 1, content: "Saved reply" }));
    const before = calls.filter((c) => c.path.startsWith("/api/projects/1/messages?")).length;
    act(() => source.onerror?.(new Event("error")));
    expect(await screen.findByText("Saved reply")).toBeInTheDocument();
    expect(source.readyState).toBe(FakeEventSource.CLOSED);
    expect(calls.filter((c) => c.path.startsWith("/api/projects/1/messages?")).length).toBeGreaterThan(before);
  });
});
