import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import { keys, useProjectId } from "@/lib/hooks";
import type { WorkflowRun } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorNote } from "@/components/ui/card";
import { statusClass, StepResults } from "@/components/workflow/StepResults";
import { isActive, runStatusText } from "@/components/workflow/runs";
import { cn, formatTime } from "@/lib/utils";

/** Every run of one workflow (AD-113): what each step did, and a retry for the step that failed. */
export function WorkflowRunsPage() {
  const pid = useProjectId();
  const workflowId = Number(useParams().workflowId);
  const [params, setParams] = useSearchParams();
  const workflow = useQuery({ queryKey: keys.workflow(pid, workflowId), queryFn: () => api.workflows.get(workflowId) });
  const runs = useInfiniteQuery({
    queryKey: keys.workflowRunList(pid, workflowId),
    queryFn: ({ pageParam }) => api.workflowRuns.list(pid, { workflow_id: workflowId, before_id: pageParam ?? undefined }),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_before_id,
  });
  const items = runs.data?.pages.flatMap((p) => p.items) ?? [];
  const chosen = Number(params.get("run")) || items[0]?.id;

  return (
    <div className="flex h-full flex-col gap-4 p-6">
      <Link to={`/projects/${pid}/workflows/${workflowId}`} className="inline-flex items-center gap-1 self-start text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden="true" /> Back to the builder
      </Link>
      <h1 className="text-lg font-semibold">
        Runs of <span className="font-mono">{workflow.data?.handle ?? "this workflow"}</span>
      </h1>
      <ErrorNote error={runs.error} />
      {runs.isPending ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : items.length === 0 ? (
        <EmptyState title="No runs yet">Runs from chat and test runs from the builder show up here.</EmptyState>
      ) : (
        <div className="flex min-h-0 flex-1 gap-4">
          <div className="w-72 shrink-0 space-y-2 overflow-auto">
            <ul aria-label="Runs" className="divide-y divide-border rounded-md border border-border">
              {items.map((run) => (
                <RunRow key={run.id} run={run} chosen={run.id === chosen} onPick={() => setParams({ run: String(run.id) })} />
              ))}
            </ul>
            {runs.hasNextPage && (
              <Button variant="outline" size="sm" disabled={runs.isFetchingNextPage} onClick={() => void runs.fetchNextPage()}>
                {runs.isFetchingNextPage ? "Loading…" : "Show older runs"}
              </Button>
            )}
          </div>
          {chosen ? <RunDetail key={chosen} pid={pid} runId={chosen} /> : null}
        </div>
      )}
    </div>
  );
}

function RunRow({ run, chosen, onPick }: { run: WorkflowRun; chosen: boolean; onPick: () => void }) {
  return (
    <li>
      <button
        type="button"
        aria-current={chosen ? "true" : undefined}
        aria-label={`Run ${run.id}, ${runStatusText[run.status]}${run.test ? ", test" : ""}`}
        className={cn("flex w-full items-center gap-2 p-3 text-left text-sm hover:bg-muted", chosen && "bg-muted")}
        onClick={onPick}
      >
        <span className="min-w-0 flex-1">{formatTime(run.created_at)}</span>
        {run.test && <Badge>Test</Badge>}
        <Badge className={statusClass[run.status]}>{runStatusText[run.status]}</Badge>
      </button>
    </li>
  );
}

function RunDetail({ pid, runId }: { pid: number; runId: number }) {
  const client = useQueryClient();
  const run = useQuery({
    queryKey: keys.workflowRun(pid, runId),
    queryFn: () => api.workflowRuns.get(runId),
    refetchInterval: (q) => (q.state.data && isActive(q.state.data) ? 3000 : false),
  });
  const retry = useMutation({
    mutationFn: () => api.workflowRuns.retry(runId),
    onSuccess: (r) => {
      client.setQueryData(keys.workflowRun(pid, runId), (old: typeof run.data) => (old ? { ...old, status: r.status, error: r.error } : old));
      void client.invalidateQueries({ queryKey: keys.workflowRuns(pid) });
    },
  });

  if (run.isPending) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (run.isError) return <ErrorNote error={run.error} />;
  const r = run.data;
  const inputs = Object.entries(r.inputs);
  return (
    <section aria-label={`Run ${r.id}`} className="min-w-0 flex-1 space-y-3 overflow-auto">
      <div className="flex flex-wrap items-center gap-2">
        <Badge className={statusClass[r.status]}>{runStatusText[r.status]}</Badge>
        {r.test && <Badge>Test</Badge>}
        <span className="text-xs text-muted-foreground">
          Started {formatTime(r.created_at)}
          {r.finished_at && `, finished ${formatTime(r.finished_at)}`}
        </span>
        {isActive(r) && <span className="text-xs text-muted-foreground">Checking again every few seconds.</span>}
      </div>
      {r.status === "waiting" && (
        <p className="text-sm">
          It's waiting for an answer on{" "}
          <Link to="/approvals" className="underline">
            Approvals
          </Link>
          .
        </p>
      )}
      {r.error && r.status === "failed" && <p className="text-sm text-destructive">{r.error}</p>}
      {inputs.length > 0 && (
        <dl aria-label="Inputs" className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          {inputs.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="font-mono text-muted-foreground">{k}</dt>
              <dd className="whitespace-pre-wrap break-words">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      <ErrorNote error={retry.error} />
      <StepResults run={r} onRetry={() => retry.mutate()} retrying={retry.isPending} />
      {r.status === "done" && r.output && (
        <div>
          <p className="text-xs font-medium">Final output</p>
          <pre className="mt-1 max-h-60 overflow-auto whitespace-pre-wrap break-words rounded bg-muted p-2 font-mono text-[11px]">{r.output}</pre>
        </div>
      )}
    </section>
  );
}
