import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type DragEvent, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { keys, useAgents, useProjectId } from "@/lib/hooks";
import type { Agent, Artifact, Task, TaskStatus } from "@/lib/types";
import { cn } from "@/lib/utils";
import { AgentBadge } from "@/components/AgentBadge";
import { ArtifactActions } from "@/components/ArtifactActions";
import { ArtifactStateBadge } from "@/components/ArtifactStateBadge";
import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";

export const COLUMNS: { status: TaskStatus; label: string }[] = [
  { status: "todo", label: "To Do" },
  { status: "in_progress", label: "In Progress" },
  { status: "in_review", label: "In Review" },
  { status: "done", label: "Done" },
];

export const tasksKey = (pid: number) => ["project", pid, "tasks"] as const;
const DRAG_TYPE = "application/x-agentdesk-task";

/** To Do, In Progress, In Review and Done. Dragging a card to a column changes its status (AD-78). */
export function BoardPage() {
  const pid = useProjectId();
  const client = useQueryClient();
  const tasks = useQuery({ queryKey: tasksKey(pid), queryFn: () => api.tasks.list(pid) });
  const artifacts = useQuery({ queryKey: keys.artifacts(pid), queryFn: () => api.artifacts.list(pid) });
  const agents = useAgents(pid);
  const [over, setOver] = useState<TaskStatus | null>(null);

  const byAgent = useMemo(() => new Map((agents.data ?? []).map((a) => [a.id, a])), [agents.data]);
  const byTask = useMemo(() => {
    const m = new Map<number, Artifact[]>();
    for (const a of artifacts.data ?? []) if (a.task_id) m.set(a.task_id, [...(m.get(a.task_id) ?? []), a]);
    return m;
  }, [artifacts.data]);

  const move = useMutation({
    mutationFn: ({ task, status }: { task: Task; status: TaskStatus }) => api.tasks.update(pid, task.id, { status }),
    onMutate: async ({ task, status }) => {
      // Move the card at once; the server's answer confirms it, an error puts it back.
      await client.cancelQueries({ queryKey: tasksKey(pid) });
      const before = client.getQueryData<Task[]>(tasksKey(pid));
      client.setQueryData<Task[]>(tasksKey(pid), (list) => list?.map((t) => (t.id === task.id ? { ...t, status } : t)));
      return { before };
    },
    onError: (_e, _v, ctx) => client.setQueryData(tasksKey(pid), ctx?.before),
    onSettled: () => client.invalidateQueries({ queryKey: ["project", pid] }),
  });

  const onDrop = (status: TaskStatus) => (e: DragEvent) => {
    e.preventDefault();
    setOver(null);
    const id = Number(e.dataTransfer.getData(DRAG_TYPE));
    const task = tasks.data?.find((t) => t.id === id);
    if (task && task.status !== status) move.mutate({ task, status });
  };

  return (
    <div className="flex h-full flex-col gap-3 p-4">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-lg font-semibold">Board</h1>
        <NewTaskForm pid={pid} />
      </div>
      <ErrorNote error={tasks.error ?? move.error} />
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 md:grid-cols-4">
        {COLUMNS.map((col) => {
          const cards = (tasks.data ?? []).filter((t) => t.status === col.status);
          return (
            <section
              key={col.status}
              aria-label={col.label}
              data-status={col.status}
              onDragOver={(e) => {
                if (e.dataTransfer.types.includes(DRAG_TYPE)) {
                  e.preventDefault();
                  e.dataTransfer.dropEffect = "move";
                  setOver(col.status);
                }
              }}
              onDragLeave={() => setOver((s) => (s === col.status ? null : s))}
              onDrop={onDrop(col.status)}
              className={cn("flex min-h-40 flex-col gap-2 overflow-auto rounded-md bg-muted p-2", over === col.status && "ring-2 ring-primary")}
            >
              <h2 className="px-1 text-sm font-medium">
                {col.label} <span className="text-muted-foreground">{cards.length}</span>
              </h2>
              {cards.map((t) => (
                <TaskCard
                  key={t.id}
                  task={t}
                  owner={t.owner_agent_id ? byAgent.get(t.owner_agent_id) : undefined}
                  artifacts={byTask.get(t.id) ?? []}
                  onMove={(status) => move.mutate({ task: t, status })}
                />
              ))}
            </section>
          );
        })}
      </div>
    </div>
  );
}

function TaskCard({
  task,
  owner,
  artifacts,
  onMove,
}: {
  task: Task;
  owner?: Agent;
  artifacts: Artifact[];
  onMove: (s: TaskStatus) => void;
}) {
  return (
    <article
      aria-label={task.title}
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData(DRAG_TYPE, String(task.id));
        e.dataTransfer.effectAllowed = "move";
      }}
      className="cursor-grab space-y-2 rounded-md border border-border bg-background p-3 shadow-sm active:cursor-grabbing"
    >
      <Link to={`/projects/${task.project_id}/tasks/${task.id}`} className="block text-sm font-medium hover:underline">
        {task.title}
      </Link>
      {owner && <AgentBadge agent={owner} />}
      {artifacts.length > 0 && (
        <ul className="space-y-2 border-t border-border pt-2">
          {artifacts.map((a) => (
            <li key={a.id} className="space-y-1 text-xs">
              <div className="flex items-center gap-2">
                <Link to={`/projects/${a.project_id}/artifacts/${a.id}`} className="min-w-0 flex-1 truncate hover:underline">
                  {a.title}
                </Link>
                <ArtifactStateBadge state={a.state} />
              </div>
              {a.state === "reviewed" && <ArtifactActions artifact={a} compact />}
            </li>
          ))}
        </ul>
      )}
      {/* Without a mouse: the same move as a drag. */}
      <Select
        aria-label={`Status of ${task.title}`}
        className="h-7 text-xs"
        value={task.status}
        onChange={(e) => onMove(e.target.value as TaskStatus)}
      >
        {COLUMNS.map((c) => (
          <option key={c.status} value={c.status}>
            {c.label}
          </option>
        ))}
      </Select>
    </article>
  );
}

function NewTaskForm({ pid }: { pid: number }) {
  const client = useQueryClient();
  const [title, setTitle] = useState("");
  const add = useMutation({
    mutationFn: () => api.tasks.create(pid, { title: title.trim() }),
    onSuccess: () => {
      setTitle("");
      client.invalidateQueries({ queryKey: ["project", pid] });
    },
  });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (title.trim()) add.mutate();
  };
  return (
    <form onSubmit={onSubmit} className="flex items-center gap-2">
      <Input aria-label="New task" placeholder="New task" className="w-64" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      <Button type="submit" size="sm" disabled={!title.trim() || add.isPending}>
        Add
      </Button>
      {add.error && <span role="alert" className="text-xs text-destructive">{(add.error as Error).message}</span>}
    </form>
  );
}
