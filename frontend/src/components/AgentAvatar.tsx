import type { Agent, Approval } from "@/lib/types";
import type { LiveRun } from "@/lib/stream";
import { cn } from "@/lib/utils";

/** Up to two letters for an agent's avatar: the first letters of its name's first two words, else its handle. */
export function initials(agent: Pick<Agent, "name" | "handle">): string {
  const words = agent.name.trim().split(/\s+/).filter(Boolean);
  const letters = words.length >= 2 ? words[0][0] + words[1][0] : (words[0] ?? agent.handle).slice(0, 2);
  return letters.toUpperCase();
}

/** An agent's round avatar on its own colour. Decorative: the @handle or name next to it says who it is. */
export function AgentAvatar({ agent, className }: { agent: Pick<Agent, "name" | "handle" | "colour">; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex size-8 shrink-0 items-center justify-center rounded-full text-xs font-bold text-slate-900",
        className,
      )}
      style={{ backgroundColor: agent.colour }}
    >
      {initials(agent)}
    </span>
  );
}

export type AgentStatus = "working" | "waiting" | "idle";

/** Working while one of its replies is streaming in; waiting while it has an approval pending; idle otherwise. */
export function agentStatus(agentId: number, live: LiveRun[], pending: Approval[]): AgentStatus {
  if (live.some((r) => r.agentId === agentId && r.status !== "failed")) return "working";
  if (pending.some((a) => a.requested_by_agent_id === agentId)) return "waiting";
  return "idle";
}

export const statusLabel: Record<AgentStatus, string> = {
  working: "Working",
  waiting: "Waiting for you",
  idle: "Idle",
};

const dot: Record<AgentStatus, string> = {
  working: "bg-success ring-4 ring-success/20",
  waiting: "bg-warning",
  idle: "bg-muted-foreground/50",
};

export function StatusDot({ status }: { status: AgentStatus }) {
  return <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-full", dot[status])} />;
}
