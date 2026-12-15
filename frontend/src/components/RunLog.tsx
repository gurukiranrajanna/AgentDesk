import type { Agent, Run } from "@/lib/types";
import { cn, formatTime } from "@/lib/utils";
import { AgentBadge } from "./AgentBadge";
import { Badge } from "./ui/card";

const statusStyle: Record<string, string> = {
  done: "bg-success/15 text-success",
  failed: "bg-destructive/15 text-destructive",
  running: "bg-warning/15 text-warning",
  queued: "bg-muted text-muted-foreground",
};

function seconds(run: Run): string | null {
  if (!run.started_at || !run.finished_at) return null;
  const ms = new Date(run.finished_at).getTime() - new Date(run.started_at).getTime();
  return `${(ms / 1000).toFixed(1)} s`;
}

/** Each agent or flow run: who ran, how it ended, the model, tokens and cost, and what went in and out (AD-102). */
export function RunLog({ runs, agents }: { runs: Run[]; agents: Map<number, Agent> }) {
  if (runs.length === 0) return <p className="text-sm text-muted-foreground">No runs.</p>;
  return (
    <ol className="space-y-2" aria-label="Run log">
      {runs.map((run) => {
        const agent = run.agent_id ? agents.get(run.agent_id) : undefined;
        const took = seconds(run);
        return (
          <li key={run.id} aria-label={`Run ${run.id}`} className="rounded-md border border-border p-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              {agent ? <AgentBadge agent={agent} /> : <span className="font-medium">{run.kind === "flow" ? "Flow" : "Agent"}</span>}
              <Badge className={cn(statusStyle[run.status])}>{run.status}</Badge>
              {run.depth > 0 && <span className="text-muted-foreground">handed off, step {run.depth}</span>}
              <span className="text-muted-foreground">{run.model || "no model"}</span>
              <span className="text-muted-foreground">
                {run.tokens_in} in / {run.tokens_out} out tokens
              </span>
              <span className="text-muted-foreground">${run.cost_usd.toFixed(4)}</span>
              {took && <span className="text-muted-foreground">{took}</span>}
              {run.started_at && (
                <time className="ml-auto text-muted-foreground" dateTime={run.started_at}>
                  {formatTime(run.started_at)}
                </time>
              )}
            </div>
            {run.error && <p className="mt-1 text-destructive">{run.error}</p>}
            {(run.input || run.output) && (
              <details className="mt-1">
                <summary className="cursor-pointer text-muted-foreground">Input and output</summary>
                {run.input && (
                  <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap rounded bg-muted p-2">{run.input}</pre>
                )}
                {run.output && (
                  <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap rounded bg-muted p-2">{run.output}</pre>
                )}
              </details>
            )}
          </li>
        );
      })}
    </ol>
  );
}
