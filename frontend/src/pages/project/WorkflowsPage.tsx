import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { keys, useProjectId } from "@/lib/hooks";
import type { Workflow } from "@/lib/types";
import { formatTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorNote } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";

/** The project's workflows, each a draft or published, and a way to start a new one (AD-112). */
export function WorkflowsPage() {
  const pid = useProjectId();
  const workflows = useQuery({ queryKey: keys.workflows(pid), queryFn: () => api.workflows.list(pid) });
  const [creating, setCreating] = useState(false);

  return (
    <div className="space-y-4 p-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold">Workflows</h1>
          <p className="text-sm text-muted-foreground">Steps your agents run in order. Publish one to run it in chat as @flow:name.</p>
        </div>
        {!creating && (
          <Button onClick={() => setCreating(true)}>
            <Plus className="size-4" aria-hidden="true" />
            New workflow
          </Button>
        )}
      </div>
      {creating && <NewWorkflow pid={pid} onCancel={() => setCreating(false)} />}
      <ErrorNote error={workflows.error} />
      {workflows.isSuccess && workflows.data.length === 0 && !creating && (
        <EmptyState title="No workflows yet">Make one to chain agents, webhooks and approvals.</EmptyState>
      )}
      {!!workflows.data?.length && (
        <ul className="divide-y divide-border rounded-md border border-border" aria-label="Workflows">
          {workflows.data.map((w) => (
            <WorkflowRow key={w.id} workflow={w} />
          ))}
        </ul>
      )}
    </div>
  );
}

export function workflowStatus(w: Workflow): { label: string; className: string } {
  if (!w.published_definition) return { label: "Draft", className: "" };
  if (w.has_unpublished_changes) return { label: "Unpublished changes", className: "bg-warning/15 text-warning" };
  return { label: "Published", className: "bg-success/15 text-success" };
}

function WorkflowRow({ workflow }: { workflow: Workflow }) {
  const status = workflowStatus(workflow);
  const steps = workflow.definition.steps.length;
  return (
    <li aria-label={workflow.name}>
      <Link to={`/projects/${workflow.project_id}/workflows/${workflow.id}`} className="flex items-center gap-3 p-3 hover:bg-muted">
        <span className="min-w-0 flex-1">
          <span className="block truncate font-mono text-sm font-medium">{workflow.handle}</span>
          <span className="block truncate text-xs text-muted-foreground">
            {workflow.description ? `${workflow.description} · ` : ""}
            {steps === 1 ? "1 step" : `${steps} steps`} · updated {formatTime(workflow.updated_at)}
          </span>
        </span>
        <Badge className={status.className}>{status.label}</Badge>
      </Link>
    </li>
  );
}

function NewWorkflow({ pid, onCancel }: { pid: number; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const client = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: () => api.workflows.create(pid, { name: name.trim().toLowerCase(), description }),
    onSuccess: (w) => {
      void client.invalidateQueries({ queryKey: keys.workflows(pid) });
      navigate(`/projects/${pid}/workflows/${w.id}`);
    },
  });
  const error = create.error instanceof ApiError ? create.error : null;
  return (
    <form
      aria-label="New workflow"
      className="space-y-3 rounded-md border border-border bg-surface p-4"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <Field id="workflow-name" label="Name" hint="Lower case letters, numbers, - and _. Used as @flow:name." error={error?.fieldMessage("name")}>
        {(props) => <Input {...props} value={name} onChange={(e) => setName(e.target.value)} placeholder="weekly-digest" autoFocus />}
      </Field>
      <Field id="workflow-description" label="What it does (optional)">
        {(props) => <Input {...props} value={description} onChange={(e) => setDescription(e.target.value)} />}
      </Field>
      {create.error && !error?.fieldMessage("name") && <ErrorNote error={create.error} />}
      <div className="flex gap-2">
        <Button type="submit" disabled={!name.trim() || create.isPending}>
          Create and open
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
