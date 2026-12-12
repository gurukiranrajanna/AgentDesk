import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { useAgents, useProjectId } from "@/lib/hooks";
import type { TaskStatus } from "@/lib/types";
import { AgentBadge } from "@/components/AgentBadge";
import { ArtifactActions } from "@/components/ArtifactActions";
import { ArtifactStateBadge } from "@/components/ArtifactStateBadge";
import { RunLog } from "@/components/RunLog";
import { Button } from "@/components/ui/button";
import { Card, ErrorNote } from "@/components/ui/card";
import { Select, Textarea } from "@/components/ui/input";
import { COLUMNS, tasksKey } from "./BoardPage";

/** One task: its description, the artifacts linked to it and the runs that worked on it (AD-29). */
export function TaskPage() {
  const pid = useProjectId();
  const id = Number(useParams().taskId);
  const client = useQueryClient();
  const key = [...tasksKey(pid), id];
  const task = useQuery({ queryKey: key, queryFn: () => api.tasks.get(pid, id) });
  const agents = useAgents(pid);
  const byAgent = useMemo(() => new Map((agents.data ?? []).map((a) => [a.id, a])), [agents.data]);
  const [description, setDescription] = useState<string | null>(null);

  const update = useMutation({
    mutationFn: (body: { status?: TaskStatus; description?: string; owner_agent_id?: number | null }) => api.tasks.update(pid, id, body),
    onSuccess: () => {
      setDescription(null);
      client.invalidateQueries({ queryKey: ["project", pid] });
    },
  });

  if (task.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (task.isError) return <div className="p-6"><ErrorNote error={task.error} /></div>;
  const t = task.data;
  const owner = t.owner_agent_id ? byAgent.get(t.owner_agent_id) : undefined;

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <Link to={`/projects/${pid}/board`} className="text-sm text-muted-foreground hover:underline">
        ← Board
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">{t.title}</h1>
        {owner && <AgentBadge agent={owner} />}
        <Select
          aria-label="Status"
          className="ml-auto w-40"
          value={t.status}
          disabled={update.isPending}
          onChange={(e) => update.mutate({ status: e.target.value as TaskStatus })}
        >
          {COLUMNS.map((c) => (
            <option key={c.status} value={c.status}>
              {c.label}
            </option>
          ))}
        </Select>
      </div>
      <ErrorNote error={update.error} />

      <section aria-labelledby="task-description" className="space-y-2">
        <h2 id="task-description" className="font-semibold">Description</h2>
        {description === null ? (
          <>
            <p className="whitespace-pre-wrap text-sm">{t.description || <span className="text-muted-foreground">No description.</span>}</p>
            <Button size="sm" variant="outline" onClick={() => setDescription(t.description)}>
              Edit description
            </Button>
          </>
        ) : (
          <>
            <Textarea aria-label="Description" rows={6} value={description} onChange={(e) => setDescription(e.target.value)} />
            <div className="flex gap-2">
              <Button size="sm" onClick={() => update.mutate({ description })} disabled={update.isPending}>
                Save
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setDescription(null)}>
                Cancel
              </Button>
            </div>
          </>
        )}
      </section>

      <section aria-labelledby="task-artifacts" className="space-y-2">
        <h2 id="task-artifacts" className="font-semibold">Artifacts</h2>
        {t.artifacts.length === 0 && <p className="text-sm text-muted-foreground">No artifacts on this task yet.</p>}
        <ul className="space-y-2">
          {t.artifacts.map((a) => (
            <li key={a.id}>
              <Card className="space-y-2 p-3">
                <div className="flex items-center gap-2">
                  <Link to={`/projects/${pid}/artifacts/${a.id}`} className="min-w-0 flex-1 truncate font-medium hover:underline">
                    {a.title}
                  </Link>
                  <ArtifactStateBadge state={a.state} />
                </div>
                <ArtifactActions artifact={a} compact />
              </Card>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="task-runs" className="space-y-2">
        <h2 id="task-runs" className="font-semibold">Run log</h2>
        <RunLog runs={t.runs} agents={byAgent} />
      </section>
    </div>
  );
}
