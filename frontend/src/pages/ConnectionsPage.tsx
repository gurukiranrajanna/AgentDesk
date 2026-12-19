import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import type {
  DiscordChannel,
  DiscordLinkCode,
  DiscordLink,
  DiscordStatus,
  Project,
  SlackChannel,
  SlackLink,
  SlackNotify,
  SlackStatus,
} from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote } from "@/components/ui/card";
import { Select } from "@/components/ui/input";

export const slackKey = ["slack"];
const channelsKey = ["slack", "channels"];
export const discordKey = ["discord"];
const discordChannelsKey = ["discord", "channels"];

/** What Slack's redirect back to this page means, keyed by its ?slack= value (AD-57). */
const RESULTS: Record<string, { ok: boolean; text: string }> = {
  connected: { ok: true, text: "Slack is connected." },
  cancelled: {
    ok: false,
    text: "Slack wasn't connected, because the request was cancelled in Slack.",
  },
  expired: {
    ok: false,
    text: "That Slack link was too old. Press Connect Slack to start again.",
  },
  failed: {
    ok: false,
    text: "Slack didn't accept the connection. Press Connect Slack to try again.",
  },
  forbidden: { ok: false, text: "Only an owner or admin can connect Slack." },
  taken: {
    ok: false,
    text: "That Slack workspace is already connected to another AgentDesk workspace.",
  },
  not_configured: { ok: false, text: "Slack isn't set up on this server yet." },
};

/** Settings > Connections: chat apps connected to this workspace (AD-57, AD-114, AD-156). */
export function ConnectionsPage() {
  const [params] = useSearchParams();
  const result = RESULTS[params.get("slack") ?? ""];
  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <div>
        <Link
          to="/settings"
          className="text-sm text-muted-foreground hover:text-foreground"
        >
          Settings
        </Link>
        <h1 className="text-2xl font-semibold">Connections</h1>
        <p className="text-sm text-muted-foreground">
          Talk to your agents from the chat apps your team already uses.
        </p>
      </div>
      {result && (
        <p
          role={result.ok ? "status" : "alert"}
          className={
            result.ok
              ? "rounded-md bg-success/10 px-3 py-2 text-sm text-success"
              : "rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive"
          }
        >
          {result.text}
        </p>
      )}
      <SlackCard />
      <DiscordCard />
    </div>
  );
}

function SlackCard() {
  const slack = useQuery({ queryKey: slackKey, queryFn: api.slack.status });
  return (
    <section aria-labelledby="slack-heading">
      <Card className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 id="slack-heading" className="font-semibold">
            Slack
          </h2>
          {slack.data && <SlackBadge status={slack.data} />}
        </div>
        <ErrorNote error={slack.error} />
        {slack.data && <SlackBody status={slack.data} />}
        {slack.data?.connected && slack.data.status === "active" && (
          <>
            <ChannelLinks canManage={slack.data.can_manage} />
            <NotifyChannel status={slack.data} />
          </>
        )}
      </Card>
    </section>
  );
}

function SlackBadge({ status }: { status: SlackStatus }) {
  if (!status.connected) return <Badge>Not connected</Badge>;
  if (status.status === "broken")
    return (
      <Badge className="bg-destructive/10 text-destructive">
        Needs reconnecting
      </Badge>
    );
  return <Badge className="bg-success/10 text-success">Active</Badge>;
}

function SlackBody({ status }: { status: SlackStatus }) {
  const client = useQueryClient();
  const connect = useMutation({
    mutationFn: api.slack.install,
    onSuccess: ({ url }) => window.location.assign(url),
  });
  const disconnect = useMutation({
    mutationFn: api.slack.disconnect,
    onSuccess: () => client.invalidateQueries({ queryKey: slackKey }),
  });

  if (!status.configured && !status.connected) {
    return (
      <p className="text-sm text-muted-foreground">
        Slack isn't set up on this server yet. Whoever runs AgentDesk sets
        AGENTDESK_PUBLIC_URL and the AGENTDESK_SLACK_ settings, then restarts
        it. The README says how.
      </p>
    );
  }
  if (!status.connected) {
    return (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">
          Connect a Slack workspace, then mention @AgentDesk in a channel to
          talk to your agents there.
        </p>
        {status.can_manage ? (
          <Button onClick={() => connect.mutate()} disabled={connect.isPending}>
            Connect Slack
          </Button>
        ) : (
          <p className="text-sm text-muted-foreground">
            Ask an owner or admin to connect Slack.
          </p>
        )}
        <ErrorNote error={connect.error} />
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <p className="text-sm">
        Connected to{" "}
        <span className="font-medium">{status.team_name || "Slack"}</span>
        {status.connected_at && (
          <> since {new Date(status.connected_at).toLocaleDateString()}</>
        )}
        .
      </p>
      {status.status === "broken" && (
        <p
          role="alert"
          className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive"
        >
          Slack stopped accepting AgentDesk (
          {status.error || "the app was removed"}). Connect Slack again to fix
          it.
        </p>
      )}
      {status.can_manage && (
        <div className="flex gap-2">
          {status.status === "broken" && (
            <Button
              onClick={() => connect.mutate()}
              disabled={connect.isPending}
            >
              Connect Slack again
            </Button>
          )}
          <Button
            variant="outline"
            onClick={() => disconnect.mutate()}
            disabled={disconnect.isPending}
          >
            Disconnect
          </Button>
        </div>
      )}
      <ErrorNote error={connect.error ?? disconnect.error} />
    </div>
  );
}

/** Which Slack channel talks to which project (AD-58). A mention of @AgentDesk there goes to that project. */
function ChannelLinks({ canManage }: { canManage: boolean }) {
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: api.projects.list,
  });
  const channels = useQuery({
    queryKey: channelsKey,
    queryFn: api.slack.channels,
  });
  return (
    <div className="space-y-2 border-t border-border pt-3">
      <h3 className="text-sm font-semibold">Channels</h3>
      <p className="text-sm text-muted-foreground">
        Link a channel to a project. Then mention @AgentDesk and an agent there,
        like @AgentDesk @ceo what's next? The replies come back in a thread.
      </p>
      <ErrorNote error={projects.error ?? channels.error} />
      {projects.data && channels.data && (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="py-1 font-medium">Project</th>
              <th className="py-1 font-medium">Slack channel</th>
            </tr>
          </thead>
          <tbody>
            {projects.data.map((project) => (
              <ChannelRow
                key={project.id}
                project={project}
                channels={channels.data}
                canManage={canManage}
              />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function NotifyChannel({ status }: { status: SlackStatus }) {
  const client = useQueryClient();
  const channels = useQuery({
    queryKey: channelsKey,
    queryFn: api.slack.channels,
  });
  const [joined, setJoined] = useState<SlackNotify | null>(null);
  const save = useMutation({
    mutationFn: (channelId: string | null) => api.slack.setNotify(channelId),
    onSuccess: (result) => {
      setJoined(result);
      return client.invalidateQueries({ queryKey: slackKey });
    },
  });
  const current = status.notify_channel_id;
  return (
    <div className="space-y-2 border-t border-border pt-3">
      <h3 className="text-sm font-semibold">Notifications</h3>
      <p className="text-sm text-muted-foreground">
        New approvals are posted here with Approve and Reject buttons, and so is
        how each workflow run ends.
      </p>
      {status.can_manage ? (
        <Select
          aria-label="Slack channel for notifications"
          value={current ?? ""}
          disabled={save.isPending || !channels.data}
          onChange={(e) => save.mutate(e.target.value || null)}
        >
          <option value="">Off</option>
          {(channels.data ?? []).map((c) => (
            <option key={c.id} value={c.id}>
              #{c.name}
              {c.is_private ? " (private)" : ""}
            </option>
          ))}
        </Select>
      ) : (
        <p className="text-sm">
          {current ? `#${status.notify_channel_name}` : "Off"}
        </p>
      )}
      {joined && joined.channel_id && !joined.bot_in_channel && (
        <p className="text-sm text-muted-foreground">
          #{joined.channel_name} is private, so type /invite @AgentDesk there in
          Slack.
        </p>
      )}
      <ErrorNote error={channels.error ?? save.error} />
    </div>
  );
}

function ChannelRow({
  project,
  channels,
  canManage,
}: {
  project: Project;
  channels: SlackChannel[];
  canManage: boolean;
}) {
  const client = useQueryClient();
  const [joined, setJoined] = useState<SlackLink | null>(null);
  const current = channels.find((c) => c.project_id === project.id);
  const link = useMutation({
    mutationFn: (channelId: string | null) =>
      api.slack.link(project.id, channelId),
    onSuccess: (result) => {
      setJoined(result);
      return client.invalidateQueries({ queryKey: channelsKey });
    },
  });
  return (
    <tr className="border-t border-border align-top">
      <td className="py-2 pr-3">{project.name}</td>
      <td className="space-y-1 py-2">
        {canManage ? (
          <Select
            aria-label={`Slack channel for ${project.name}`}
            value={current?.id ?? ""}
            disabled={link.isPending}
            onChange={(e) => link.mutate(e.target.value || null)}
          >
            <option value="">Not linked</option>
            {channels.map((c) => (
              <option
                key={c.id}
                value={c.id}
                disabled={c.project_id !== null && c.project_id !== project.id}
              >
                #{c.name}
                {c.is_private ? " (private)" : ""}
              </option>
            ))}
          </Select>
        ) : (
          <span>{current ? `#${current.name}` : "Not linked"}</span>
        )}
        {joined && !joined.bot_in_channel && (
          <p className="text-muted-foreground">
            #{joined.channel_name} is private, so type /invite @AgentDesk there
            in Slack.
          </p>
        )}
        <ErrorNote error={link.error} />
      </td>
    </tr>
  );
}

/** AD-156: Discord, in place of WhatsApp. Add the bot with Discord's own page, then pick the server here. */
function DiscordCard() {
  const discord = useQuery({
    queryKey: discordKey,
    queryFn: api.discord.status,
  });
  const d = discord.data;
  return (
    <section aria-labelledby="discord-heading">
      <Card className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 id="discord-heading" className="font-semibold">
            Discord
          </h2>
          {d && <DiscordBadge status={d} />}
        </div>
        <ErrorNote error={discord.error} />
        {d && <DiscordBody status={d} />}
        {d?.connected && d.status === "active" && (
          <>
            <DiscordAccount />
            <DiscordChannels canManage={d.can_manage} />
          </>
        )}
      </Card>
    </section>
  );
}

function DiscordBadge({ status }: { status: DiscordStatus }) {
  if (!status.connected) return <Badge>Not connected</Badge>;
  if (status.status === "broken")
    return (
      <Badge className="bg-destructive/10 text-destructive">
        Needs reconnecting
      </Badge>
    );
  return <Badge className="bg-success/10 text-success">Active</Badge>;
}

function DiscordBody({ status }: { status: DiscordStatus }) {
  const client = useQueryClient();
  const disconnect = useMutation({
    mutationFn: api.discord.disconnect,
    onSuccess: () => client.invalidateQueries({ queryKey: discordKey }),
  });

  if (!status.configured && !status.connected) {
    return (
      <p className="text-sm text-muted-foreground">
        Discord isn't set up on this server yet. Whoever runs AgentDesk sets
        AGENTDESK_PUBLIC_URL and the AGENTDESK_DISCORD_ settings, then restarts
        it. The README says how.
      </p>
    );
  }
  if (!status.connected || status.status === "broken") {
    return (
      <div className="space-y-2">
        {status.status === "broken" ? (
          <p
            role="alert"
            className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive"
          >
            Discord stopped accepting AgentDesk (
            {status.error || "the bot was removed"}). Add the bot again if it
            was removed, then pick the server.
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">
            Connect a Discord server, then use /agentdesk in a channel to talk
            to your agents there.
          </p>
        )}
        {status.can_manage ? (
          <DiscordConnect status={status} />
        ) : (
          <p className="text-sm text-muted-foreground">
            Ask an owner or admin to connect Discord.
          </p>
        )}
        {status.connected && status.can_manage && (
          <Button
            variant="outline"
            onClick={() => disconnect.mutate()}
            disabled={disconnect.isPending}
          >
            Disconnect
          </Button>
        )}
        <ErrorNote error={disconnect.error} />
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <p className="text-sm">
        Connected to{" "}
        <span className="font-medium">{status.guild_name || "Discord"}</span>
        {status.connected_at && (
          <> since {new Date(status.connected_at).toLocaleDateString()}</>
        )}
        .
      </p>
      {status.can_manage && (
        <Button
          variant="outline"
          onClick={() => disconnect.mutate()}
          disabled={disconnect.isPending}
        >
          Disconnect
        </Button>
      )}
      <ErrorNote error={disconnect.error} />
    </div>
  );
}

/** Step 1 adds the bot on Discord's own page. Step 2 picks the server it was added to. */
function DiscordConnect({ status }: { status: DiscordStatus }) {
  const client = useQueryClient();
  const servers = useQuery({
    queryKey: ["discord", "servers"],
    queryFn: api.discord.servers,
  });
  const [picked, setPicked] = useState("");
  const connect = useMutation({
    mutationFn: (guildId: string) => api.discord.connect(guildId),
    onSuccess: () => client.invalidateQueries({ queryKey: discordKey }),
  });
  const free = (servers.data ?? []).filter((s) => !s.taken);
  return (
    <ol className="list-decimal space-y-2 pl-5 text-sm">
      <li>
        <a
          href={status.invite_url}
          target="_blank"
          rel="noopener noreferrer"
          className="font-medium text-primary hover:underline"
        >
          Add the AgentDesk bot to your Discord server
        </a>
        . Discord opens in a new tab.
      </li>
      <li className="space-y-2">
        <span>Pick the server you added it to.</span>
        <div className="flex gap-2">
          <Select
            aria-label="Discord server"
            value={picked}
            onChange={(e) => setPicked(e.target.value)}
            disabled={!servers.data}
          >
            <option value="">
              {free.length ? "Pick a server" : "No server yet"}
            </option>
            {free.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
          <Button
            onClick={() => connect.mutate(picked)}
            disabled={!picked || connect.isPending}
          >
            Connect Discord
          </Button>
          <Button
            variant="outline"
            onClick={() => servers.refetch()}
            disabled={servers.isFetching}
          >
            Refresh
          </Button>
        </div>
        <ErrorNote error={servers.error ?? connect.error} />
      </li>
    </ol>
  );
}

/** AD-157: each member links their own Discord account once, so their messages come in as theirs. */
function DiscordAccount() {
  const client = useQueryClient();
  const me = useQuery({ queryKey: ["discord", "me"], queryFn: api.discord.me });
  const [code, setCode] = useState<DiscordLinkCode | null>(null);
  const make = useMutation({
    mutationFn: api.discord.linkCode,
    onSuccess: setCode,
  });
  const unlink = useMutation({
    mutationFn: api.discord.unlinkMe,
    onSuccess: () => {
      setCode(null);
      return client.invalidateQueries({ queryKey: ["discord", "me"] });
    },
  });
  return (
    <div className="space-y-2 border-t border-border pt-3">
      <h3 className="text-sm font-semibold">Your Discord account</h3>
      {me.data?.linked ? (
        <div className="flex items-center justify-between gap-2 text-sm">
          <span>
            Linked
            {me.data.discord_username && <> to {me.data.discord_username}</>}.
            Your messages in Discord come in as yours.
          </span>
          <Button
            variant="outline"
            onClick={() => unlink.mutate()}
            disabled={unlink.isPending}
          >
            Unlink
          </Button>
        </div>
      ) : (
        <div className="space-y-2 text-sm">
          <p className="text-muted-foreground">
            Discord doesn't share your email with AgentDesk, so link your
            account once before you talk to agents there.
          </p>
          <Button onClick={() => make.mutate()} disabled={make.isPending}>
            Link my Discord account
          </Button>
          {code && (
            <p role="status">
              In Discord, type{" "}
              <code className="rounded bg-muted px-1">
                /agentdesk link code:{code.code}
              </code>{" "}
              before{" "}
              {new Date(code.expires_at).toLocaleTimeString([], {
                hour: "numeric",
                minute: "2-digit",
              })}
              . Then refresh this page.
            </p>
          )}
        </div>
      )}
      <ErrorNote error={me.error ?? make.error ?? unlink.error} />
    </div>
  );
}

/** Which Discord channel talks to which project (AD-156). /agentdesk there goes to that project. */
function DiscordChannels({ canManage }: { canManage: boolean }) {
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: api.projects.list,
  });
  const channels = useQuery({
    queryKey: discordChannelsKey,
    queryFn: api.discord.channels,
  });
  return (
    <div className="space-y-2 border-t border-border pt-3">
      <h3 className="text-sm font-semibold">Channels</h3>
      <p className="text-sm text-muted-foreground">
        Link a channel to a project. Then type /agentdesk ask there, with a
        message like @ceo what's next? The replies come back in Discord.
      </p>
      <ErrorNote error={projects.error ?? channels.error} />
      {projects.data && channels.data && (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="py-1 font-medium">Project</th>
              <th className="py-1 font-medium">Discord channel</th>
            </tr>
          </thead>
          <tbody>
            {projects.data.map((project) => (
              <DiscordChannelRow
                key={project.id}
                project={project}
                channels={channels.data}
                canManage={canManage}
              />
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function DiscordChannelRow({
  project,
  channels,
  canManage,
}: {
  project: Project;
  channels: DiscordChannel[];
  canManage: boolean;
}) {
  const client = useQueryClient();
  const current = channels.find((c) => c.project_id === project.id);
  const link = useMutation({
    mutationFn: (channelId: string | null): Promise<DiscordLink | null> =>
      api.discord.link(project.id, channelId),
    onSuccess: () => client.invalidateQueries({ queryKey: discordChannelsKey }),
  });
  return (
    <tr className="border-t border-border align-top">
      <td className="py-2 pr-3">{project.name}</td>
      <td className="space-y-1 py-2">
        {canManage ? (
          <Select
            aria-label={`Discord channel for ${project.name}`}
            value={current?.id ?? ""}
            disabled={link.isPending}
            onChange={(e) => link.mutate(e.target.value || null)}
          >
            <option value="">Not linked</option>
            {channels.map((c) => (
              <option
                key={c.id}
                value={c.id}
                disabled={c.project_id !== null && c.project_id !== project.id}
              >
                #{c.name}
              </option>
            ))}
          </Select>
        ) : (
          <span>{current ? `#${current.name}` : "Not linked"}</span>
        )}
        <ErrorNote error={link.error} />
      </td>
    </tr>
  );
}
