import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { EmptyState, ErrorNote } from "@/components/ui/card";

export function useProjectId(): number {
  const { projectId } = useParams();
  return Number(projectId);
}

/** One project: a sidebar for its agents and flows, and the work area. */
export function ProjectPage() {
  const pid = useProjectId();
  const project = useQuery({ queryKey: ["project", pid], queryFn: () => api.projects.get(pid) });

  if (project.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (project.isError) return <div className="p-6"><ErrorNote error={project.error} /></div>;

  return (
    <div className="flex h-full">
      <aside aria-label="Project sidebar" className="w-60 shrink-0 border-r border-border p-4">
        <h2 className="truncate font-semibold">{project.data.name}</h2>
      </aside>
      <section className="flex-1 overflow-auto p-6">
        <EmptyState title="Nothing here yet">Messages, tasks and artifacts for this project will show here.</EmptyState>
      </section>
    </div>
  );
}
