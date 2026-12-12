import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { signedIn } from "@/test/session";
import type { LlmKey } from "@/lib/types";

const at = "2026-12-12T09:00:00";
const key = (over: Partial<LlmKey> = {}): LlmKey => ({ id: 1, provider: "anthropic", last4: "a1b2", is_default: true, created_at: at, ...over });

describe("LLM key entry (AD-103)", () => {
  it("saves a key, clears the box and shows only its last four", async () => {
    let list: LlmKey[] = [];
    const { calls } = fakeApi({
      ...signedIn,
      "GET /api/keys": () => list,
      "POST /api/keys": (body: { api_key: string }) => {
        const k = key({ last4: body.api_key.slice(-4) });
        list = [k];
        return k;
      },
    });
    renderApp("/settings");
    const user = userEvent.setup();
    const box = await screen.findByLabelText("Add your Anthropic API key");
    expect(box).toHaveAttribute("type", "password");
    await user.type(box, "sk-ant-secret-wxyz");
    await user.click(screen.getByRole("button", { name: "Save key" }));
    const row = await screen.findByRole("listitem", { name: "Anthropic key ending wxyz" });
    expect(row).toHaveTextContent("•••• wxyz");
    expect(row).toHaveTextContent("Default");
    expect(screen.queryByText(/secret/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Add another key")).toHaveValue("");
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ provider: "anthropic", api_key: "sk-ant-secret-wxyz", is_default: true });
  });

  it("tests a key and shows that it works", async () => {
    fakeApi({ ...signedIn, "GET /api/keys": [key()], "POST /api/keys/1/test": { ok: true, model: "claude-opus-5-5", error: null } });
    renderApp("/settings");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Test key" }));
    expect(await screen.findByRole("status")).toHaveTextContent("The key works (claude-opus-5-5).");
  });

  it("tests a key and shows why it failed", async () => {
    fakeApi({
      ...signedIn,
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
    fakeApi({ ...signedIn, "GET /api/projects": [], "GET /api/keys": [] });
    renderApp("/");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Settings" }));
    expect(await screen.findByRole("heading", { name: "Settings" })).toBeInTheDocument();
  });
});
