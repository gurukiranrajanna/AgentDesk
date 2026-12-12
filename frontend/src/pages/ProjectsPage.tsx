import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { Card, EmptyState, ErrorNote } from "@/components/ui/card";

/** Every project, newest last, each linking to its page. */
export function ProjectsPage() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects.list });

  return (
    <div className="mx-auto max-w-3xl space-y-4 p-6">
      <h1 className="text-2xl font-semibold">Projects</h1>
      <ErrorNote error={projects.error} />
      {projects.data?.length === 0 && <EmptyState title="No projects yet" />}
      <ul className="space-y-2">
        {projects.data?.map((p) => (
          <li key={p.id}>
            <Card className="p-0">
              <Link to={`/projects/${p.id}`} className="block p-4 hover:bg-muted">
                <span className="font-medium">{p.name}</span>
                {p.description && <span className="block text-sm text-muted-foreground">{p.description}</span>}
              </Link>
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}
