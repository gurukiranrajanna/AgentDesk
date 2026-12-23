import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { agent, project } from "@/test/data";
import { signedIn } from "@/test/session";
import type { Agent, LlmKey, LlmProvider } from "@/lib/types";

const at = "2026-12-23T08:00:00Z";
const llmKey = (over: Partial<LlmKey>): LlmKey => ({
  id: 1, provider: "anthropic", model: "claude-opus-5-5", base_url: null, last4: "wxyz", is_default: true, created_at: at, ...over,
});
const keyList = [
  llmKey({ id: 1 }),
  llmKey({ id: 2, provider: "ollama", model: "llama3.2", base_url: "http://localhost:11434", last4: "", is_default: false }),
];
const provider = (id: string, name: string, free = false): LlmProvider => ({
  id, name, default_model: "", needs_key: true, takes_base_url: false, default_base_url: "", available: true, free,
});
const providers = [provider("anthropic", "Anthropic"), provider("ollama", "Ollama", true)];

const paidCto = agent({
  id: 3, name: "CTO", handle: "cto",
  runs_on: { provider: "anthropic", provider_name: "Anthropic", model: "claude-opus-5-5", paid: true, source: "project" },
});
const freeTester = agent({
  id: 4, name: "Tester", handle: "tester", llm_key_id: 2, model: null,
  runs_on: { provider: "ollama", provider_name: "Ollama", model: "llama3.2", paid: false, source: "agent" },
});

function setup(initial: Agent[], extra: Record<string, unknown> = {}) {
  let list = initial;
  const api = fakeApi({
    ...signedIn,
    "GET /api/projects/1": project(),
    "GET /api/projects/1/agents": () => list,
    "GET /api/keys": keyList,
    "GET /api/keys/providers": providers,
    "POST /api/projects/1/agents": (body: Agent) => {
      const a = agent({ ...body, id: 10 });
      list = [...list, a];
      return a;
    },
    "PATCH /api/projects/1/agents/3": (body: Partial<Agent>) => {
      const a = { ...paidCto, ...body };
      list = [a, freeTester];
      return a;
    },
    ...extra,
  });
  return api;
}

describe("per-agent model choice (AD-159)", () => {
  it("shows which agents run on a paid model and which on a free one", async () => {
    setup([paidCto, freeTester]);
    renderApp("/projects/1/agents");
    const cto = await screen.findByRole("button", { name: "Edit CTO" });
    expect(within(cto).getByText("Paid")).toBeInTheDocument();
    expect(cto).toHaveTextContent("claude-opus-5-5");
    const tester = screen.getByRole("button", { name: "Edit Tester" });
    expect(within(tester).getByText("Free")).toBeInTheDocument();
    expect(tester).toHaveTextContent("llama3.2");
  });

  it("adds an agent on a free local key with its own model", async () => {
    const { calls } = setup([]);
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New agent" }));
    await user.type(screen.getByLabelText("Name"), "Engineer");
    await user.type(screen.getByLabelText("Handle"), "se1");
    const picker = screen.getByLabelText("Model");
    await screen.findByRole("option", { name: "Ollama · llama3.2" });
    await user.selectOptions(picker, "2");
    expect(screen.getByText(/Free: runs on your own computer/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Model name"), "qwen3:8b");
    await user.click(screen.getByRole("button", { name: "Add agent" }));
    await screen.findByRole("button", { name: "Edit Engineer" });
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "Engineer", handle: "se1", colour: "#DDE8FB", system_prompt: "", llm_key_id: 2, model: "qwen3:8b",
    });
  });

  it("says when a key is paid", async () => {
    setup([paidCto]);
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit CTO" }));
    await screen.findByRole("option", { name: "Anthropic · claude-opus-5-5 (…wxyz)" });
    expect(screen.getByRole("option", { name: "Project's key · claude-opus-5-5" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Model"), "1");
    expect(screen.getByText("Paid: each run is charged to this key.")).toBeInTheDocument();
  });

  it("goes back to the project's key with null", async () => {
    const { calls } = setup([freeTester], {
      "PATCH /api/projects/1/agents/4": (body: Partial<Agent>) => ({ ...freeTester, ...body }),
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit Tester" }));
    await screen.findByRole("option", { name: "Ollama · llama3.2" });
    expect(screen.getByLabelText("Model")).toHaveValue("2");
    await user.selectOptions(screen.getByLabelText("Model"), "");
    expect(screen.queryByLabelText("Model name")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("button", { name: "New agent" });
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ llm_key_id: null, model: null });
  });

  it("leaves the key and model out of a save that doesn't change them", async () => {
    const { calls } = setup([paidCto]);
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit CTO" }));
    await user.type(screen.getByLabelText("Instructions"), "Plan.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await screen.findByRole("button", { name: "New agent" });
    const sent = calls.find((c) => c.method === "PATCH")?.body;
    expect(sent).not.toHaveProperty("llm_key_id");
    expect(sent).not.toHaveProperty("model");
  });

  it("shows a bad model name under the model field", async () => {
    setup([], {
      "POST /api/projects/1/agents": () => {
        throw apiError(422, "Invalid model", [{ field: "body.model", message: "Enter a model name like llama3.2." }]);
      },
    });
    renderApp("/projects/1/agents");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "New agent" }));
    await user.type(screen.getByLabelText("Name"), "Engineer");
    await user.type(screen.getByLabelText("Handle"), "se1");
    await screen.findByRole("option", { name: "Ollama · llama3.2" });
    await user.selectOptions(screen.getByLabelText("Model"), "2");
    await user.type(screen.getByLabelText("Model name"), "bad name");
    await user.click(screen.getByRole("button", { name: "Add agent" }));
    expect(await screen.findByText("Enter a model name like llama3.2.")).toHaveAttribute("id", "agent-model-error");
  });
});
