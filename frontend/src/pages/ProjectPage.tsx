import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { Columns3, FileText, Menu, MessageSquare, Play, Users, Workflow, X } from "lucide-react";
import { useAgents, useProject, useProjectId } from "@/lib/hooks";
import { ProjectStreamContext, useProjectApprovals } from "@/lib/live";
import { useMessageStream } from "@/lib/stream";
import { AgentAvatar, agentStatus, StatusDot, statusLabel } from "@/components/AgentAvatar";
import { useFlows } from "@/components/FlowLauncher";
import { ProjectHeader } from "@/components/ProjectHeader";
import { ErrorNote } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export { useProjectId } from "@/lib/hooks";

const sections = [
  { to: "", label: "Chat", end: true, icon: MessageSquare },
  { to: "board", label: "Board", icon: Columns3 },
  { to: "artifacts", label: "Artifacts", icon: FileText },
  { to: "agents", label: "Agents", icon: Users },
  { to: "workflows", label: "Workflows", icon: Workflow },
];

const heading = "mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground";

/**
 * One project: a sidebar with its sections, team and flows, then the chosen section (AD-96, redesigned).
 * On a phone the sidebar opens as a drawer from a menu button above the page (AD-64).
 */
export function ProjectPage() {
  const pid = useProjectId();
  const project = useProject(pid);
  const agents = useAgents(pid);
  const flows = useFlows(pid);
  const approvals = useProjectApprovals(pid);
  const stream = useMessageStream(pid);
  const pending = (approvals.data ?? []).filter((a) => a.status === "pending");
  const [menuOpen, setMenuOpen] = useState(false);

  if (project.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (project.isError) return <div className="p-6"><ErrorNote error={project.error} /></div>;

  const sidebar = (ids: string) => (
    <>
      <div className="flex items-center gap-2.5 rounded-[10px] border border-border bg-surface px-2.5 py-2">
        <span aria-hidden="true" className="flex size-6 items-center justify-center rounded-md bg-accent text-xs font-bold">
          {project.data.name.slice(0, 1).toUpperCase()}
        </span>
        <span className="truncate text-sm font-semibold">{project.data.name}</span>
      </div>

      <nav aria-label="Project sections" className="flex flex-col gap-0.5">
        {sections.map(({ to, label, end, icon: Icon }) => (
          <NavLink
            key={label}
            to={to}
            end={end}
            onClick={() => setMenuOpen(false)}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm",
                isActive ? "bg-muted font-medium text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
              )
            }
          >
            <Icon className="size-4" aria-hidden="true" />
            {label}
          </NavLink>
        ))}
      </nav>

      <section aria-labelledby={`${ids}-agents`}>
        <h3 id={`${ids}-agents`} className={heading}>
          Team
        </h3>
        {agents.data?.length === 0 && <p className="text-sm text-muted-foreground">No agents yet.</p>}
        <ul className="space-y-0.5">
          {agents.data?.map((a) => {
            const status = agentStatus(a.id, stream.live, pending);
            return (
              <li key={a.id} className={cn("flex items-center gap-2.5 rounded-lg px-2 py-1.5", status === "working" && "bg-surface")}>
                <AgentAvatar agent={a} className="size-7 text-[11px]" />
                <span className="min-w-0 flex-1 leading-tight">
                  <span className="block truncate text-sm font-medium">@{a.handle}</span>
                  <span
                    className={cn(
                      "block truncate text-xs",
                      status === "working" ? "text-success" : status === "waiting" ? "text-warning" : "text-muted-foreground",
                    )}
                  >
                    {status === "idle" ? a.name : statusLabel[status]}
                  </span>
                </span>
                <StatusDot status={status} />
              </li>
            );
          })}
        </ul>
      </section>

      <section aria-labelledby={`${ids}-flows`}>
        <h3 id={`${ids}-flows`} className={heading}>
          Flows
        </h3>
        {flows.data?.length === 0 && <p className="text-sm text-muted-foreground">No flows yet.</p>}
        <ul className="space-y-0.5">
          {flows.data?.map((f) => (
            <li key={f.id} className="flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm" title={f.description || undefined}>
              <Play className="size-3 shrink-0 text-primary" aria-hidden="true" />
              <span className="truncate font-mono text-xs">{f.handle}</span>
              {f.needs_approval && <span className="ml-auto shrink-0 text-[11px] text-warning">(asks first)</span>}
            </li>
          ))}
        </ul>
      </section>
    </>
  );

  return (
    <ProjectStreamContext.Provider value={stream}>
      <div className="flex h-full">
        <aside aria-label="Project sidebar" className="hidden w-64 shrink-0 flex-col gap-6 overflow-auto md:flex border-r border-border bg-sidebar p-4">
          {sidebar("sidebar")}
        </aside>
        {menuOpen && (
          <div className="fixed inset-0 z-40 flex md:hidden">
            <div role="dialog" aria-modal="true" aria-label="Project menu" className="flex w-72 max-w-[85%] flex-col gap-6 overflow-auto border-r border-border bg-sidebar p-4">
              <button
                type="button"
                aria-label="Close project menu"
                className="self-end rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                onClick={() => setMenuOpen(false)}
              >
                <X className="size-5" aria-hidden="true" />
              </button>
              {sidebar("menu")}
            </div>
            <button type="button" aria-label="Close project menu" tabIndex={-1} className="flex-1 bg-black/50" onClick={() => setMenuOpen(false)} />
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center gap-2 border-b border-border px-3 py-2 md:hidden">
            <button
              type="button"
              aria-label="Open project menu"
              aria-expanded={menuOpen}
              className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
              onClick={() => setMenuOpen(true)}
            >
              <Menu className="size-5" aria-hidden="true" />
            </button>
            <span className="text-sm text-muted-foreground">Sections, team and flows</span>
          </div>
          <ProjectHeader project={project.data} />
          <div className="min-h-0 flex-1 overflow-auto">
            <Outlet />
          </div>
        </div>
      </div>
    </ProjectStreamContext.Provider>
  );
}
