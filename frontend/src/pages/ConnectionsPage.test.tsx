import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { signedIn } from "@/test/session";
import type { SlackStatus } from "@/lib/types";

function slack(over: Partial<SlackStatus> = {}): SlackStatus {
  return {
    configured: true,
    connected: false,
    status: null,
    team_name: "",
    error: "",
    connected_at: null,
    can_manage: true,
    ...over,
  };
}

const region = async () =>
  within(await screen.findByRole("region", { name: "Slack" }));

describe("Connections page (AD-57)", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends an owner to Slack to connect", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    const api = fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "POST /api/slack/install": {
        url: "https://slack.com/oauth/v2/authorize?state=x",
      },
    });
    renderApp("/settings/connections");
    expect(
      await (await region()).findByText("Not connected"),
    ).toBeInTheDocument();
    await userEvent.click(
      (await region()).getByRole("button", { name: "Connect Slack" }),
    );
    expect(assign).toHaveBeenCalledWith(
      "https://slack.com/oauth/v2/authorize?state=x",
    );
    expect(
      api.calls.some(
        (c) => c.method === "POST" && c.path === "/api/slack/install",
      ),
    ).toBe(true);
  });

  it("shows a connected workspace as active, and says how the install went", async () => {
    const api = fakeApi({
      ...signedIn,
      "GET /api/slack": slack({
        connected: true,
        status: "active",
        team_name: "Acme",
        connected_at: "2026-12-18T10:00:00",
      }),
      "DELETE /api/slack": undefined,
    });
    renderApp("/settings/connections?slack=connected");
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Slack is connected.",
    );
    expect(await (await region()).findByText("Active")).toBeInTheDocument();
    expect((await region()).getByText("Acme")).toBeInTheDocument();
    await userEvent.click(
      (await region()).getByRole("button", { name: "Disconnect" }),
    );
    expect(
      api.calls.some((c) => c.method === "DELETE" && c.path === "/api/slack"),
    ).toBe(true);
  });

  it("asks for a reconnect when Slack stopped accepting the token", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack({
        connected: true,
        status: "broken",
        team_name: "Acme",
        error: "token_revoked",
      }),
    });
    renderApp("/settings/connections");
    expect(
      await (await region()).findByText("Needs reconnecting"),
    ).toBeInTheDocument();
    expect((await region()).getByRole("alert")).toHaveTextContent(
      "token_revoked",
    );
    expect(
      (await region()).getByRole("button", { name: "Connect Slack again" }),
    ).toBeInTheDocument();
  });

  it("tells members who can connect, and an unset server what's missing", async () => {
    fakeApi({ ...signedIn, "GET /api/slack": slack({ can_manage: false }) });
    const { unmount } = renderApp("/settings/connections?slack=cancelled");
    expect(
      await (
        await region()
      ).findByText("Ask an owner or admin to connect Slack."),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("cancelled in Slack");
    expect(
      (await region()).queryByRole("button", { name: "Connect Slack" }),
    ).not.toBeInTheDocument();
    unmount();

    fakeApi({ ...signedIn, "GET /api/slack": slack({ configured: false }) });
    renderApp("/settings/connections");
    expect(
      await (await region()).findByText(/isn't set up on this server yet/),
    ).toBeInTheDocument();
  });
});
