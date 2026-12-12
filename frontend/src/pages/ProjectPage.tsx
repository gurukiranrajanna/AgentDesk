import { NavLink, Outlet } from "react-router-dom";
import { useAgents, useProject, useProjectId } from "@/lib/hooks";
import { AgentBadge } from "@/components/AgentBadge";
import { useFlows } from "@/components/FlowLauncher";
import { ProjectHeader } from "@/components/ProjectHeader";
import { ErrorNote } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export { useProjectId } from "@/lib/hooks";

const tabs = [
  { to: "", label: "Chat", end: true },
  { to: "board", label: "Board" },
  { to: "artifacts", label: "Artifacts" },
  { to: "agents", label: "Agents" },
];

/** One project: a sidebar for its agents, tabs for its parts, and the chosen part (AD-96). */
export function ProjectPage() {
  const pid = useProjectId();
  const project = useProject(pid);
  const agents = useAgents(pid);
  const flows = useFlows(pid);

  if (project.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (project.isError) return <div className="p-6"><ErrorNote error={project.error} /></div>;

  return (
    <div className="flex h-full">
      <aside aria-label="Project sidebar" className="w-60 shrink-0 space-y-4 overflow-auto border-r border-border p-4">
        <section aria-labelledby="sidebar-agents">
          <h3 id="sidebar-agents" className="mb-1 text-xs font-medium uppercase text-muted-foreground">
            Agents
          </h3>
          {agents.data?.length === 0 && <p className="text-sm text-muted-foreground">No agents yet.</p>}
          <ul className="space-y-1">
            {agents.data?.map((a) => (
              <li key={a.id} className="flex items-center gap-2 text-sm">
                <AgentBadge agent={a} />
                <span className="truncate text-muted-foreground">{a.name}</span>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="sidebar-flows">
          <h3 id="sidebar-flows" className="mb-1 text-xs font-medium uppercase text-muted-foreground">
            Flows
          </h3>
          {flows.data?.length === 0 && <p className="text-sm text-muted-foreground">No flows yet.</p>}
          <ul className="space-y-1">
            {flows.data?.map((f) => (
              <li key={f.id} className="text-sm" title={f.description || undefined}>
                <span className="font-mono text-xs">{f.handle}</span>
                {f.needs_approval && <span className="ml-1 text-xs text-muted-foreground">(asks first)</span>}
              </li>
            ))}
          </ul>
        </section>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <ProjectHeader project={project.data} />
        <nav aria-label="Project sections" className="flex gap-1 border-b border-border px-4">
          {tabs.map((t) => (
            <NavLink
              key={t.label}
              to={t.to}
              end={t.end}
              className={({ isActive }) =>
                cn(
                  "border-b-2 px-3 py-2 text-sm",
                  isActive ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground",
                )
              }
            >
              {t.label}
            </NavLink>
          ))}
        </nav>
        <div className="min-h-0 flex-1 overflow-auto">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
