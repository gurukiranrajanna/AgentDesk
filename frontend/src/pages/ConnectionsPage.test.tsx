import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { fakeApi } from "@/test/fakeApi";
import { renderApp } from "@/test/render";
import { signedIn } from "@/test/session";
import type { DiscordStatus, SlackStatus } from "@/lib/types";

function slack(over: Partial<SlackStatus> = {}): SlackStatus {
  return {
    configured: true,
    connected: false,
    status: null,
    team_name: "",
    error: "",
    connected_at: null,
    can_manage: true,
    notify_channel_id: null,
    notify_channel_name: "",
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
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack({ can_manage: false }),
      "GET /api/discord": discord({ can_manage: false }),
    });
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

describe("Slack notifications channel (AD-61)", () => {
  const channels = [
    { id: "C0ALERTS", name: "alerts", is_private: false, project_id: null },
    { id: "G0OPS", name: "ops", is_private: true, project_id: null },
  ];

  it("lets an owner pick, change and turn off the notify channel", async () => {
    let picked: string | null = null;
    const api = fakeApi({
      ...signedIn,
      "GET /api/slack": () =>
        slack({
          connected: true,
          status: "active",
          notify_channel_id: picked,
          notify_channel_name: picked === "G0OPS" ? "ops" : "alerts",
        }),
      "GET /api/projects": [],
      "GET /api/slack/channels": channels,
      "PUT /api/slack/notify-channel": (body: unknown) => {
        picked = (body as { channel_id: string | null }).channel_id;
        return {
          channel_id: picked,
          channel_name: picked === "G0OPS" ? "ops" : "alerts",
          bot_in_channel: picked !== "G0OPS",
        };
      },
    });
    renderApp("/settings/connections");
    const select = await (
      await region()
    ).findByRole("combobox", { name: "Slack channel for notifications" });
    await vi.waitFor(() => expect(select).toBeEnabled());
    expect(select).toHaveValue("");

    await userEvent.selectOptions(select, "C0ALERTS");
    await vi.waitFor(() => expect(select).toHaveValue("C0ALERTS"));
    await userEvent.selectOptions(select, "G0OPS");
    expect(
      await (await region()).findByText(/#ops is private, so type \/invite/),
    ).toBeInTheDocument();
    await userEvent.selectOptions(select, "");
    await vi.waitFor(() => expect(select).toHaveValue(""));
    expect(
      api.calls
        .filter((c) => c.path === "/api/slack/notify-channel")
        .map((c) => c.body),
    ).toEqual([
      { channel_id: "C0ALERTS" },
      { channel_id: "G0OPS" },
      { channel_id: null },
    ]);
  });

  it("shows members the notify channel without letting them change it", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack({
        connected: true,
        status: "active",
        can_manage: false,
        notify_channel_id: "C0ALERTS",
        notify_channel_name: "alerts",
      }),
      "GET /api/projects": [],
      "GET /api/slack/channels": channels,
    });
    renderApp("/settings/connections");
    expect(await (await region()).findByText("#alerts")).toBeInTheDocument();
    expect(
      (await region()).queryByRole("combobox", {
        name: "Slack channel for notifications",
      }),
    ).not.toBeInTheDocument();
  });
});

describe("Connections settings (AD-114)", () => {
  it("shows Slack as active with its notify channel, and a Discord card", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack({
        connected: true,
        status: "active",
        team_name: "Acme",
        notify_channel_id: "C0ALERTS",
        notify_channel_name: "alerts",
      }),
      "GET /api/projects": [],
      "GET /api/slack/channels": [
        { id: "C0ALERTS", name: "alerts", is_private: false, project_id: null },
        { id: "C0OPS", name: "ops", is_private: false, project_id: null },
      ],
      "PUT /api/slack/notify-channel": {
        channel_id: "C0OPS",
        channel_name: "ops",
        bot_in_channel: true,
      },
    });
    renderApp("/settings/connections");
    const slackCard = await region();
    expect(await slackCard.findByText("Active")).toBeInTheDocument();
    const select = await slackCard.findByRole("combobox", {
      name: "Slack channel for notifications",
    });
    await vi.waitFor(() => expect(select).toHaveValue("C0ALERTS"));
    await userEvent.selectOptions(select, "C0OPS");
    expect(screen.getByRole("region", { name: "Discord" })).toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: "WhatsApp" }),
    ).not.toBeInTheDocument();
  });

  it("sums up the connections on the settings page", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/keys": [],
      "GET /api/keys/providers": [],
      "GET /api/settings": {
        daily_spend_cap_usd: null,
        timezone: "Asia/Kolkata",
        spend_today_usd: 0,
      },
      "GET /api/slack": slack({
        connected: true,
        status: "active",
        team_name: "Acme",
        notify_channel_id: "C0ALERTS",
        notify_channel_name: "alerts",
      }),
      "GET /api/discord": discord({
        connected: true,
        status: "active",
        guild_name: "Acme HQ",
      }),
    });
    renderApp("/settings");
    expect(
      await screen.findByText(
        "Slack: connected to Acme, notifications in #alerts.",
      ),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Discord: connected to Acme HQ."),
    ).toBeInTheDocument();
  });
});

function discord(over: Partial<DiscordStatus> = {}): DiscordStatus {
  return {
    configured: true,
    connected: false,
    status: null,
    guild_id: "",
    guild_name: "",
    error: "",
    connected_at: null,
    invite_url:
      "https://discord.com/oauth2/authorize?client_id=11&scope=bot+applications.commands",
    can_manage: true,
    ...over,
  };
}

const discordRegion = async () =>
  within(await screen.findByRole("region", { name: "Discord" }));

describe("Discord connection (AD-156)", () => {
  it("lets an owner add the bot, then pick the server it was added to", async () => {
    let status = discord();
    const api = fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "GET /api/discord": () => status,
      "GET /api/discord/servers": [
        { id: "22", name: "Acme HQ", taken: false },
        { id: "23", name: "Someone else's", taken: true },
      ],
      "PUT /api/discord/server": (body: { guild_id: string }) => {
        status = discord({
          connected: true,
          status: "active",
          guild_id: body.guild_id,
          guild_name: "Acme HQ",
        });
        return status;
      },
      "GET /api/projects": [{ id: 1, name: "Website" }],
      "GET /api/discord/channels": [
        { id: "33", name: "general", project_id: null },
      ],
      "PUT /api/projects/1/discord-channel": {
        project_id: 1,
        channel_id: "33",
        channel_name: "general",
      },
    });
    renderApp("/settings/connections");
    const card = await discordRegion();
    expect(await card.findByText("Not connected")).toBeInTheDocument();
    expect(
      card.getByRole("link", {
        name: "Add the AgentDesk bot to your Discord server",
      }),
    ).toHaveAttribute(
      "href",
      expect.stringContaining("discord.com/oauth2/authorize"),
    );
    const server = card.getByRole("combobox", { name: "Discord server" });
    await vi.waitFor(() =>
      expect(within(server).getAllByRole("option")).toHaveLength(2),
    );
    expect(
      within(server).queryByText("Someone else's"),
    ).not.toBeInTheDocument();
    await userEvent.selectOptions(server, "22");
    await userEvent.click(
      card.getByRole("button", { name: "Connect Discord" }),
    );
    expect(await card.findByText("Active")).toBeInTheDocument();
    expect(
      api.calls.find(
        (c) => c.method === "PUT" && c.path === "/api/discord/server",
      )?.body,
    ).toEqual({
      guild_id: "22",
    });

    await userEvent.selectOptions(
      await card.findByRole("combobox", {
        name: "Discord channel for Website",
      }),
      "33",
    );
    await vi.waitFor(() =>
      expect(
        api.calls.some(
          (c) =>
            c.method === "PUT" && c.path === "/api/projects/1/discord-channel",
        ),
      ).toBe(true),
    );
  });

  it("tells a member to ask an owner, and explains when the server has no bot set up", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "GET /api/discord": discord({ can_manage: false }),
    });
    renderApp("/settings/connections");
    expect(
      await (
        await discordRegion()
      ).findByText("Ask an owner or admin to connect Discord."),
    ).toBeInTheDocument();
  });

  it("says what to set when Discord isn't set up on the server", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "GET /api/discord": discord({ configured: false, invite_url: "" }),
    });
    renderApp("/settings/connections");
    expect(
      await (await discordRegion()).findByText(/AGENTDESK_DISCORD_ settings/),
    ).toBeInTheDocument();
  });

  it("shows a broken connection and how to fix it", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "GET /api/discord": discord({
        connected: true,
        status: "broken",
        guild_name: "Acme HQ",
        error: "Discord answered 401 (0)",
      }),
      "GET /api/discord/servers": [],
    });
    renderApp("/settings/connections");
    const card = await discordRegion();
    expect(await card.findByText("Needs reconnecting")).toBeInTheDocument();
    expect(card.getByRole("alert")).toHaveTextContent("Discord answered 401");
    expect(
      card.getByRole("button", { name: "Disconnect" }),
    ).toBeInTheDocument();
  });
});

describe("Discord account link (AD-157)", () => {
  const connected = () =>
    discord({ connected: true, status: "active", guild_name: "Acme HQ" });

  it("gives a member a code to type in Discord", async () => {
    fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "GET /api/discord": connected(),
      "GET /api/discord/me": { linked: false, discord_username: "" },
      "POST /api/discord/link-code": {
        code: "ABCD-EFGH",
        expires_at: "2026-12-19T10:10:00Z",
      },
      "GET /api/projects": [],
      "GET /api/discord/channels": [],
    });
    renderApp("/settings/connections");
    const card = await discordRegion();
    await userEvent.click(
      await card.findByRole("button", { name: "Link my Discord account" }),
    );
    expect(await card.findByRole("status")).toHaveTextContent(
      "/agentdesk link code:ABCD-EFGH",
    );
  });

  it("shows a linked account and lets them unlink it", async () => {
    let linked = true;
    const api = fakeApi({
      ...signedIn,
      "GET /api/slack": slack(),
      "GET /api/discord": connected(),
      "GET /api/discord/me": () => ({
        linked,
        discord_username: linked ? "pat" : "",
      }),
      "DELETE /api/discord/me": () => {
        linked = false;
        return undefined;
      },
      "GET /api/projects": [],
      "GET /api/discord/channels": [],
    });
    renderApp("/settings/connections");
    const card = await discordRegion();
    expect(await card.findByText(/Linked to pat/)).toBeInTheDocument();
    await userEvent.click(card.getByRole("button", { name: "Unlink" }));
    expect(
      await card.findByRole("button", { name: "Link my Discord account" }),
    ).toBeInTheDocument();
    expect(
      api.calls.some(
        (c) => c.method === "DELETE" && c.path === "/api/discord/me",
      ),
    ).toBe(true);
  });
});
