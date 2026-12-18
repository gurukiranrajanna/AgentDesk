import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useReducer, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Bot, CircleCheck, Globe, Rocket } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { keys, useAgents, useProjectId } from "@/lib/hooks";
import type { Workflow, WorkflowDefinition, WorkflowStepType } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, ErrorNote } from "@/components/ui/card";
import { Canvas, type StepMark } from "@/components/workflow/Canvas";
import { fromDefinition, reduceDraft, toDefinition, type Draft, type DraftAction } from "@/components/workflow/draft";
import { StepPanel } from "@/components/workflow/StepPanel";
import { workflowStatus } from "./WorkflowsPage";

/** One workflow, opened from the list (AD-112) and built on a canvas (AD-52). */
export function WorkflowBuilderPage() {
  const pid = useProjectId();
  const id = Number(useParams().workflowId);
  const workflow = useQuery({ queryKey: keys.workflow(pid, id), queryFn: () => api.workflows.get(id) });

  if (workflow.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (workflow.isError) return <div className="p-6"><ErrorNote error={workflow.error} /></div>;
  return <Builder key={workflow.data.id} workflow={workflow.data} />;
}

const adders: { type: WorkflowStepType; label: string; icon: typeof Bot }[] = [
  { type: "agent", label: "Add agent step", icon: Bot },
  { type: "webhook", label: "Add webhook step", icon: Globe },
  { type: "approval", label: "Add approval step", icon: CircleCheck },
];

/** A publish refusal's problems, each tied to the step it names (fields look like definition.steps.N). */
export function publishProblems(error: unknown, definition: WorkflowDefinition | undefined) {
  if (!(error instanceof ApiError) || error.status !== 422) return [];
  return error.details.map((d) => {
    const n = /^definition\.steps\.(\d+)/.exec(d.field ?? "")?.[1];
    return { message: d.message, step: n === undefined ? undefined : definition?.steps[Number(n)]?.id };
  });
}

function Builder({ workflow }: { workflow: Workflow }) {
  const pid = workflow.project_id;
  const client = useQueryClient();
  const agents = useAgents(pid);
  const [saved, setSaved] = useState(() => fromDefinition(workflow.definition));
  const [draft, rawDispatch] = useReducer(reduceDraft, saved);
  const [picked, setSelected] = useState<string | null>(null);
  const selected = picked && draft.steps.some((s) => s.id === picked) ? picked : null;
  const definition = useMemo(() => toDefinition(draft), [draft]);
  const dirty = JSON.stringify(definition) !== JSON.stringify(toDefinition(saved));

  const stored = (w: Workflow, from: Draft) => {
    client.setQueryData(keys.workflow(pid, w.id), w);
    void client.invalidateQueries({ queryKey: keys.workflows(pid) });
    setSaved(from);
  };
  const save = useMutation({
    mutationFn: () => api.workflows.update(workflow.id, { definition }),
    onSuccess: (w) => stored(w, draft),
  });
  // AD-54: publishing saves any unsaved changes first, so what goes live is what's on the canvas.
  const publish = useMutation({
    mutationFn: async ({ from, def }: { from: Draft; def: WorkflowDefinition }) => {
      if (dirty) stored(await api.workflows.update(workflow.id, { definition: def }), from);
      return api.workflows.publish(workflow.id);
    },
    onSuccess: (w) => client.setQueryData(keys.workflow(pid, w.id), w),
    onSettled: () => void client.invalidateQueries({ queryKey: keys.workflows(pid) }),
  });
  const problems = publishProblems(publish.error, publish.variables?.def);
  const marks: Record<string, StepMark> = Object.fromEntries(problems.filter((p) => p.step).map((p) => [p.step, "problem"]));
  const dispatch = (action: DraftAction) => {
    if (publish.isError || publish.isSuccess) publish.reset();
    rawDispatch(action);
  };

  const live = !!workflow.published_definition && !workflow.has_unpublished_changes && !dirty;
  const busy = save.isPending || publish.isPending;
  const status = workflowStatus(dirty && workflow.published_definition ? { ...workflow, has_unpublished_changes: true } : workflow);
  return (
    <div className="flex h-full flex-col gap-3 p-6">
      <Link to={`/projects/${pid}/workflows`} className="inline-flex items-center gap-1 self-start text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden="true" /> All workflows
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-lg font-semibold">{workflow.handle}</h1>
        <Badge className={status.className}>{status.label}</Badge>
        <span className="text-xs text-muted-foreground" role="status">
          {publish.isPending ? "Publishing…" : save.isPending ? "Saving…" : dirty ? "Changes not saved" : "All changes saved"}
        </span>
        <div className="ml-auto flex gap-2">
          <Button variant="outline" disabled={!dirty || busy} onClick={() => save.mutate()}>
            Save draft
          </Button>
          <Button
            disabled={draft.steps.length === 0 || live || busy}
            title={live ? "This version is already live." : undefined}
            onClick={() => publish.mutate({ from: draft, def: definition })}
          >
            <Rocket className="size-4" aria-hidden="true" />
            {workflow.published_definition ? "Publish changes" : "Publish"}
          </Button>
        </div>
      </div>
      {workflow.description && <p className="text-sm text-muted-foreground">{workflow.description}</p>}
      <ErrorNote error={save.error} />
      {publish.isSuccess && (
        <p role="status" className="rounded-md bg-success/10 px-3 py-2 text-sm text-success">
          Published. Type <span className="font-mono">{workflow.handle}</span> in a chat to run it.
        </p>
      )}
      {problems.length > 0 ? (
        <div role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          <p className="font-medium">{(publish.error as Error).message} Fix these, then publish again:</p>
          <ul aria-label="What to fix before publishing" className="mt-1 list-disc space-y-0.5 pl-5">
            {problems.map((p, i) => (
              <li key={i}>
                {p.step ? (
                  <button type="button" className="text-left underline" onClick={() => setSelected(p.step ?? null)}>
                    {p.message}
                  </button>
                ) : (
                  p.message
                )}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <ErrorNote error={publish.error} />
      )}
      <div role="toolbar" aria-label="Add a step" className="flex flex-wrap gap-2">
        {adders.map(({ type, label, icon: Icon }) => (
          <Button
            key={type}
            size="sm"
            variant="outline"
            disabled={draft.steps.length >= 20}
            onClick={() => dispatch({ type: "add", stepType: type, agent: agents.data?.[0]?.handle })}
          >
            <Icon className="size-4" aria-hidden="true" />
            {label}
          </Button>
        ))}
      </div>
      <div className="flex min-h-0 flex-1 gap-3">
        {draft.steps.length === 0 ? (
          <div className="flex flex-1 items-center justify-center rounded-md border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
            Add a first step. Each new step joins the end of the chain; drag steps around and redraw the arrows as you like.
          </div>
        ) : (
          <Canvas draft={draft} dispatch={dispatch} selected={selected} onSelect={setSelected} marks={marks} />
        )}
        <StepPanel draft={draft} dispatch={dispatch} selected={selected} agents={agents.data ?? []} onClose={() => setSelected(null)} onRenamed={setSelected} />
      </div>
    </div>
  );
}
