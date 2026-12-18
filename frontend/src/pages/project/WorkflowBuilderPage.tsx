import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import { keys, useProjectId } from "@/lib/hooks";
import { Badge, ErrorNote } from "@/components/ui/card";
import { workflowStatus } from "./WorkflowsPage";

/** One workflow, opened from the list (AD-112). The canvas comes in AD-52. */
export function WorkflowBuilderPage() {
  const pid = useProjectId();
  const id = Number(useParams().workflowId);
  const workflow = useQuery({ queryKey: keys.workflow(pid, id), queryFn: () => api.workflows.get(id) });

  if (workflow.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (workflow.isError) return <div className="p-6"><ErrorNote error={workflow.error} /></div>;
  const w = workflow.data;
  const status = workflowStatus(w);
  return (
    <div className="space-y-4 p-6">
      <Link to={`/projects/${pid}/workflows`} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden="true" /> Workflows
      </Link>
      <div className="flex items-center gap-3">
        <h1 className="font-mono text-lg font-semibold">{w.handle}</h1>
        <Badge className={status.className}>{status.label}</Badge>
      </div>
      {w.description && <p className="text-sm text-muted-foreground">{w.description}</p>}
      <ol aria-label="Steps" className="space-y-1 text-sm">
        {w.definition.steps.map((s, n) => (
          <li key={s.id}>
            {n + 1}. {s.name || s.id} ({s.type})
          </li>
        ))}
      </ol>
    </div>
  );
}
