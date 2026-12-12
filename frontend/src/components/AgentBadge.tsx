import type { Agent } from "@/lib/types";
import { cn } from "@/lib/utils";

/** An agent's @handle on its own colour, used in chat, the sidebar and the board. */
export function AgentBadge({ agent, className }: { agent: Pick<Agent, "handle" | "colour">; className?: string }) {
  return (
    <span
      className={cn("inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium text-slate-900", className)}
      style={{ backgroundColor: agent.colour }}
    >
      @{agent.handle}
    </span>
  );
}
