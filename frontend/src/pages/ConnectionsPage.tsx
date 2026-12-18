import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import type { SlackStatus } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote } from "@/components/ui/card";

export const slackKey = ["slack"];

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

/** Settings > Connections: chat apps connected to this workspace (AD-57, AD-114). */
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
