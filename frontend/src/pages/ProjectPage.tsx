import { NavLink, Outlet } from "react-router-dom";
import { useAgents, useProject, useProjectId } from "@/lib/hooks";
import { AgentBadge } from "@/components/AgentBadge";
import { EmptyState, ErrorNote } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export { useProjectId } from "@/lib/hooks";

const tabs = [
  { to: "", label: "Chat", end: true },
  { to: "agents", label: "Agents" },
];

/** One project: a sidebar for its agents, tabs for its parts, and the chosen part (AD-96). */
export function ProjectPage() {
  const pid = useProjectId();
  const project = useProject(pid);
  const agents = useAgents(pid);

  if (project.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (project.isError) return <div className="p-6"><ErrorNote error={project.error} /></div>;

  return (
    <div className="flex h-full">
      <aside aria-label="Project sidebar" className="w-60 shrink-0 space-y-4 overflow-auto border-r border-border p-4">
        <h2 className="truncate font-semibold">{project.data.name}</h2>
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
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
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
        <section className="min-h-0 flex-1 overflow-auto">
          <Outlet />
        </section>
      </div>
    </div>
  );
}

export function ProjectHome() {
  return (
    <div className="p-6">
      <EmptyState title="Nothing here yet">Messages, tasks and artifacts for this project will show here.</EmptyState>
    </div>
  );
}
