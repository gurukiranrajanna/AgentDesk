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
      "GET /api/projects": [],
      "GET /api/slack/channels": [],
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

describe("Slack channels linked to projects (AD-58)", () => {
  const projects = [
    {
      id: 1,
      name: "Website",
      description: "",
      llm_key_id: null,
      created_at: "2026-12-01T00:00:00",
    },
    {
      id: 2,
      name: "Ops",
      description: "",
      llm_key_id: null,
      created_at: "2026-12-01T00:00:00",
    },
  ];
  const channels = (websiteLinked: boolean) => [
    { id: "G0HR", name: "hr", is_private: true, project_id: null },
    {
      id: "C0WEB",
      name: "website",
      is_private: false,
      project_id: websiteLinked ? 1 : null,
    },
  ];

  it("links a channel to a project, and says when the bot must be invited", async () => {
    let linked = false;
    const api = fakeApi({
      ...signedIn,
      "GET /api/slack": slack({ connected: true, status: "active" }),
      "GET /api/projects": projects,
      "GET /api/slack/channels": () => channels(linked),
      "PUT /api/projects/1/slack-channel": () => {
        linked = true;
        return {
          project_id: 1,
          channel_id: "C0WEB",
          channel_name: "website",
          bot_in_channel: true,
        };
      },
      "PUT /api/projects/2/slack-channel": {
        project_id: 2,
        channel_id: "G0HR",
        channel_name: "hr",
        bot_in_channel: false,
      },
    });
    renderApp("/settings/connections");
    const website = await (
      await region()
    ).findByRole("combobox", { name: "Slack channel for Website" });
    expect(website).toHaveValue("");
    await userEvent.selectOptions(website, "C0WEB");
    expect(
      api.calls.find(
        (c) => c.method === "PUT" && c.path === "/api/projects/1/slack-channel",
      )?.body,
    ).toEqual({ channel_id: "C0WEB" });
    await vi.waitFor(() => expect(website).toHaveValue("C0WEB"));

    const ops = (await region()).getByRole("combobox", {
      name: "Slack channel for Ops",
    });
    expect(
      within(ops).getByRole("option", { name: "#website" }),
    ).toBeDisabled(); // already Website's
    await userEvent.selectOptions(ops, "G0HR");
    expect(
      await (await region()).findByText(/type \/invite @AgentDesk/),
    ).toBeInTheDocument();
  });

  it("shows members the links without letting them change them", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack({
        connected: true,
        status: "active",
        can_manage: false,
      }),
      "GET /api/projects": projects,
      "GET /api/slack/channels": channels(true),
    });
    renderApp("/settings/connections");
    expect(await (await region()).findByText("#website")).toBeInTheDocument();
    expect((await region()).queryByRole("combobox")).not.toBeInTheDocument();
  });
});
