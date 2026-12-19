import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";

export const summaryKey = (pid: number) => ["project", pid, "summary"] as const;

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/**
 * The project's name, its agents, open tasks and approvals waiting, and the model in use (AD-108).
 * Anything that changes a task or decides an approval refreshes ["project", id], which includes this.
 */
export function ProjectHeader({ project }: { project: Project }) {
  const summary = useQuery({ queryKey: summaryKey(project.id), queryFn: () => api.projects.summary(project.id) });
  const s = summary.data;
  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-3.5 sm:px-6">
      <h1 className="text-lg font-semibold">{project.name}</h1>
      {s && (
        <>
          <p aria-label="Project summary" className="text-sm text-muted-foreground">
            {plural(s.agents, "agent")} · {plural(s.open_tasks, "open task")} ·{" "}
            {s.approvals_waiting > 0 ? (
              <Link to="/approvals" className="font-medium text-warning hover:underline">
                {plural(s.approvals_waiting, "approval")} waiting
              </Link>
            ) : (
              "no approvals waiting"
            )}
          </p>
          <p aria-label="Model" className="ml-auto rounded-full border border-border px-3 py-1 text-xs text-foreground/80">
            <span className="font-mono">{s.model}</span>
            {s.key.status === "set" ? (
              <span className="text-muted-foreground">
                {" "}
                · {s.key.last4 ? `key ending ${s.key.last4}` : "Ollama, no key"}
                {s.key.source === "project" ? " (this project)" : ""}
              </span>
            ) : (
              <>
                {" "}
                · <Link to="/settings" className="text-destructive hover:underline">No LLM key. Add one in Settings</Link>
              </>
            )}
          </p>
        </>
      )}
    </header>
  );
}
