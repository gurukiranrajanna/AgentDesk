import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { signedIn } from "@/test/session";
import type { LlmKey, LlmProvider } from "@/lib/types";

const at = "2026-12-12T09:00:00";
const key = (over: Partial<LlmKey> = {}): LlmKey => ({
  id: 1,
  provider: "anthropic",
  model: "claude-opus-5-5",
  base_url: null,
  last4: "a1b2",
  is_default: true,
  created_at: at,
  ...over,
});
const provider = (over: Partial<LlmProvider> & { id: string; name: string }): LlmProvider => ({
  default_model: "",
  needs_key: true,
  takes_base_url: false,
  default_base_url: "",
  available: true,
  ...over,
});
const providers: LlmProvider[] = [
  provider({ id: "anthropic", name: "Anthropic", default_model: "claude-opus-5-5" }),
  provider({ id: "openai", name: "OpenAI", default_model: "gpt-6.2-sol" }),
  provider({ id: "gemini", name: "Google Gemini", default_model: "gemini-3.8-flash" }),
  provider({
    id: "ollama",
    name: "Ollama",
    default_model: "llama3.2",
    needs_key: false,
    takes_base_url: true,
    default_base_url: "http://localhost:11434",
  }),
  provider({ id: "openrouter", name: "OpenRouter" }),
];
const withProviders = { "GET /api/keys/providers": providers };
const BAD_URL = "Enter an address that starts with http:// or https://.";

describe("LLM key entry (AD-103)", () => {
  it("saves a key, clears the box and shows only its last four", async () => {
    let list: LlmKey[] = [];
    const { calls } = fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": () => list,
      "POST /api/keys": (body: { api_key: string }) => {
        const k = key({ last4: body.api_key.slice(-4) });
        list = [k];
        return k;
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    expect(await screen.findByRole("heading", { name: "Add your first key" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /Anthropic/ })).toHaveAttribute("aria-checked", "true");
    const box = screen.getByLabelText("Anthropic API key");
    expect(box).toHaveAttribute("type", "password");
    expect(screen.getByLabelText("Model")).toHaveValue("claude-opus-5-5");
    await user.type(box, "sk-ant-secret-wxyz");
    await user.click(screen.getByRole("button", { name: "Save key" }));
    const row = await screen.findByRole("listitem", { name: "Anthropic key ending wxyz" });
    expect(row).toHaveTextContent("•••• wxyz");
    expect(row).toHaveTextContent("claude-opus-5-5");
    expect(row).toHaveTextContent("Default");
    expect(screen.queryByText(/secret/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Anthropic API key")).toHaveValue("");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ provider: "anthropic", api_key: "sk-ant-secret-wxyz", is_default: true });
  });

  it("tests a key and shows that it works", async () => {
    fakeApi({ ...signedIn, ...withProviders, "GET /api/keys": [key()], "POST /api/keys/1/test": { ok: true, model: "claude-opus-5-5", error: null } });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Test key" }));
    expect(await screen.findByRole("status")).toHaveTextContent("The key works (claude-opus-5-5).");
  });

  it("tests a key and shows why it failed", async () => {
    fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": [key()],
      "POST /api/keys/1/test": { ok: false, model: null, error: { code: "auth", message: "Anthropic didn't accept this key." } },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Test key" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Anthropic didn't accept this key.");
  });

  it("makes another key the default and removes one after asking", async () => {
    let list = [key({ id: 1 }), key({ id: 2, last4: "zz99", is_default: false })];
    const { calls } = fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": () => list,
      "POST /api/keys/2/default": () => {
        list = [key({ id: 1, is_default: false }), key({ id: 2, last4: "zz99", is_default: true })];
        return list[1];
      },
      "DELETE /api/keys/1": () => {
        list = list.filter((k) => k.id !== 1);
        return undefined;
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    const second = await screen.findByRole("listitem", { name: "Anthropic key ending zz99" });
    await user.click(within(second).getByRole("button", { name: "Make default" }));
    expect(await within(second).findByText("Default")).toBeInTheDocument();

    const first = screen.getByRole("listitem", { name: "Anthropic key ending a1b2" });
    await user.click(within(first).getByRole("button", { name: "Remove" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(within(screen.getByRole("group", { name: "Remove key ending a1b2?" })).getByRole("button", { name: "Remove" }));
    await screen.findByRole("button", { name: "Test key" });
    expect(screen.queryByRole("listitem", { name: "Anthropic key ending a1b2" })).not.toBeInTheDocument();
  });

  it("is reachable from the top bar", async () => {
    fakeApi({ ...signedIn, ...withProviders, "GET /api/projects": [], "GET /api/keys": [] });
    renderApp("/");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Settings" }));
    expect(await screen.findByRole("heading", { name: "Settings" })).toBeInTheDocument();
  });
});

describe("LLM keys for more providers (AD-158)", () => {
  it("adds an OpenAI key with its own model, without making it the default", async () => {
    let list: LlmKey[] = [key()];
    const { calls } = fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": () => list,
      "POST /api/keys": (body: { api_key: string; model: string }) => {
        const k = key({ id: 2, provider: "openai", model: body.model, last4: body.api_key.slice(-4), is_default: false });
        list = [...list, k];
        return k;
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /OpenAI/ }));
    expect(screen.getByLabelText("OpenAI API key")).toHaveAttribute("placeholder", "sk-…");
    expect(screen.getByLabelText("Model")).toHaveValue("gpt-6.2-sol");
    expect(screen.getByLabelText("Make it the default key")).not.toBeChecked();
    await user.type(screen.getByLabelText("OpenAI API key"), "sk-proj-secret-9876");
    await user.clear(screen.getByLabelText("Model"));
    await user.type(screen.getByLabelText("Model"), "gpt-6-luna");
    await user.click(screen.getByRole("button", { name: "Save key" }));
    const row = await screen.findByRole("listitem", { name: "OpenAI key ending 9876" });
    expect(row).toHaveTextContent("gpt-6-luna");
    expect(row).not.toHaveTextContent("Default");
    expect(await screen.findByRole("status")).toHaveTextContent("OpenAI key saved.");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      provider: "openai",
      api_key: "sk-proj-secret-9876",
      model: "gpt-6-luna",
      is_default: false,
    });
  });

  it("adds Ollama with a server address and no key", async () => {
    let list: LlmKey[] = [key()];
    const { calls } = fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": () => list,
      "POST /api/keys": () => {
        const k = key({ id: 3, provider: "ollama", model: "llama3.2", last4: "", base_url: "http://localhost:11434", is_default: false });
        list = [...list, k];
        return k;
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /Ollama/ }));
    expect(screen.queryByLabelText(/API key/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Ollama server address")).toHaveValue("http://localhost:11434");
    await user.click(screen.getByRole("button", { name: "Save Ollama" }));
    const row = await screen.findByRole("listitem", { name: "Ollama server at http://localhost:11434" });
    expect(row).toHaveTextContent("llama3.2");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      provider: "ollama",
      base_url: "http://localhost:11434",
      is_default: false,
    });
  });

  it("asks for a model where the provider has no default", async () => {
    fakeApi({ ...signedIn, ...withProviders, "GET /api/keys": [key()] });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /OpenRouter/ }));
    await user.type(screen.getByLabelText("OpenRouter API key"), "sk-or-v1-secret");
    expect(screen.getByRole("button", { name: "Save key" })).toBeDisabled();
    await user.type(screen.getByLabelText("Model"), "openai/gpt-6-luna");
    expect(screen.getByRole("button", { name: "Save key" })).toBeEnabled();
  });

  it("shows the server's message under the right field", async () => {
    fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": [key()],
      "POST /api/keys": () => {
        throw apiError(422, BAD_URL, [{ field: "body.base_url", message: BAD_URL }]);
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /Ollama/ }));
    await user.clear(screen.getByLabelText("Ollama server address"));
    await user.type(screen.getByLabelText("Ollama server address"), "localhost:11434");
    await user.click(screen.getByRole("button", { name: "Save Ollama" }));
    expect(await screen.findByText(BAD_URL)).toBeInTheDocument();
    expect(screen.getByLabelText("Ollama server address")).toHaveAttribute("aria-invalid", "true");
  });

  it("can't pick Ollama on a hosted server", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/keys/providers": providers.map((p) => (p.id === "ollama" ? { ...p, available: false } : p)),
      "GET /api/keys": [key()],
    });
    renderApp("/settings");
    expect(await screen.findByRole("radio", { name: /Ollama/ })).toBeDisabled();
  });

  it("changes a saved key's model", async () => {
    let list: LlmKey[] = [key({ provider: "gemini", model: "gemini-3.8-flash", last4: "5678" })];
    const { calls } = fakeApi({
      ...signedIn,
      ...withProviders,
      "GET /api/keys": () => list,
      "PATCH /api/keys/1": (body: { model: string }) => {
        list = [{ ...list[0], model: body.model }];
        return list[0];
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    const row = await screen.findByRole("listitem", { name: "Google Gemini key ending 5678" });
    await user.click(within(row).getByRole("button", { name: "Change model" }));
    const box = within(row).getByLabelText("Model");
    await user.clear(box);
    await user.type(box, "gemini-3.6-flash");
    await user.click(within(row).getByRole("button", { name: "Save model" }));
    expect(await within(row).findByText("gemini-3.6-flash")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ model: "gemini-3.6-flash" });
  });
});
