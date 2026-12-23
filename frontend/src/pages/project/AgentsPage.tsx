import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { keys, useAgents, useProject, useProjectId } from "@/lib/hooks";
import type { Agent, AgentDraft, LlmKey, LlmProvider, RunsOn } from "@/lib/types";
import { AgentBadge } from "@/components/AgentBadge";
import { Button } from "@/components/ui/button";
import { Card, EmptyState, ErrorNote } from "@/components/ui/card";
import { Field, Input, Select, Textarea } from "@/components/ui/input";

type Draft = Required<Pick<AgentDraft, "name" | "handle" | "colour" | "system_prompt">> & {
  llm_key_id: number | null;
  model: string;
};
const blank: Draft = { name: "", handle: "", colour: "#DDE8FB", system_prompt: "", llm_key_id: null, model: "" };

// The same query keys as the Settings page, so a key added there shows up here at once.
const keysKey = ["keys"];
const providersKey = ["llm-providers"];

function toDraft(agent: Agent): Draft {
  const { name, handle, colour, system_prompt } = agent;
  return { name, handle, colour, system_prompt, llm_key_id: agent.llm_key_id ?? null, model: agent.model ?? "" };
}

/** What to send: the four text fields always, the key and model only when they are set or have changed (AD-159). */
function body(draft: Draft, agent: Agent | null): AgentDraft {
  const { name, handle, colour, system_prompt } = draft;
  const out: AgentDraft = { name, handle, colour, system_prompt };
  const model = draft.llm_key_id === null ? null : draft.model.trim() || null;
  if (agent ? draft.llm_key_id !== (agent.llm_key_id ?? null) : draft.llm_key_id !== null) out.llm_key_id = draft.llm_key_id;
  if (agent ? model !== (agent.model ?? null) || "llm_key_id" in out : model !== null) out.model = model;
  return out;
}

/** "Paid" or "Free" beside an agent, with the model it runs on (AD-159). */
function ModelTag({ runsOn }: { runsOn: RunsOn }) {
  return (
    <span className="ml-auto flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
      <span className="hidden truncate sm:inline">{runsOn.model}</span>
      <span
        className={
          runsOn.paid
            ? "rounded-full border border-border px-2 py-0.5 text-foreground"
            : "rounded-full bg-muted px-2 py-0.5 text-foreground"
        }
      >
        {runsOn.paid ? "Paid" : "Free"}
      </span>
    </span>
  );
}

/** A project's agents: list them, add one, change one, remove one (AD-99). */
export function AgentsPage() {
  const pid = useProjectId();
  const agents = useAgents(pid);
  const [editing, setEditing] = useState<Agent | "new" | null>(null);

  return (
    <div className="grid gap-6 p-6 lg:grid-cols-[1fr_1.2fr]">
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h1 className="text-lg font-semibold">Agents</h1>
          <div className="flex gap-2">
            <StarterTeamButton />
            <Button size="sm" onClick={() => setEditing("new")}>
              New agent
            </Button>
          </div>
        </div>
        <ErrorNote error={agents.error} />
        {agents.data && agents.data.length > 0 && <ReviewerPicker agents={agents.data} />}
        {agents.data?.length === 0 && (
          <EmptyState title="No agents yet">
            Add one to call it with @handle in chat, or add the starter team: a CEO, CTO, software engineer, tester and
            scrum master.
          </EmptyState>
        )}
        <ul className="space-y-2">
          {agents.data?.map((a) => (
            <li key={a.id}>
              <button
                type="button"
                onClick={() => setEditing(a)}
                aria-label={`Edit ${a.name}`}
                aria-current={editing !== "new" && editing?.id === a.id}
                className="flex w-full items-center gap-3 rounded-md border border-border p-3 text-left hover:bg-muted aria-[current=true]:border-primary"
              >
                <AgentBadge agent={a} />
                <span className="truncate">{a.name}</span>
                {a.runs_on && <ModelTag runsOn={a.runs_on} />}
              </button>
            </li>
          ))}
        </ul>
      </div>
      {editing && (
        <AgentEditor
          key={editing === "new" ? "new" : editing.id}
          agent={editing === "new" ? null : editing}
          onDone={() => setEditing(null)}
        />
      )}
    </div>
  );
}

/** AD-160: pick an agent to review every other agent's reply before you read it, or turn reviews off. */
function ReviewerPicker({ agents }: { agents: Agent[] }) {
  const pid = useProjectId();
  const project = useProject(pid);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (agentId: number | null) => api.projects.update(pid, { evaluator_agent_id: agentId }),
    onSuccess: (updated) => client.setQueryData(keys.project(pid), updated),
  });
  if (!project.data) return null;
  const current = project.data.evaluator_agent_id ?? null;
  return (
    <div className="space-y-1 rounded-md border border-border p-3">
      <label htmlFor="reviewer" className="text-sm font-medium">
        Reviewer
      </label>
      <p className="text-xs text-muted-foreground">
        The reviewer reads every other agent&apos;s reply and says whether it looks right before you act on it. Each
        review is one more model call.
      </p>
      <Select
        id="reviewer"
        value={current ?? ""}
        disabled={save.isPending}
        onChange={(e) => save.mutate(e.target.value ? Number(e.target.value) : null)}
      >
        <option value="">Off</option>
        {agents.map((a) => (
          <option key={a.id} value={a.id}>
            @{a.handle} ({a.name})
          </option>
        ))}
      </Select>
      <ErrorNote error={save.error} />
    </div>
  );
}

/** The handles the software starter team adds; they match backend/app/templates.py. */
export const STARTER_HANDLES = ["ceo", "cto", "se1", "tester", "scrum"];
const ALREADY_HERE = "The starter team is already here";

/** One click adds the software starter team; agents whose handle exists already stay as they are (AD-100).
 * When all five are already in the project, the button says so in a tooltip on hover and keyboard focus,
 * not as text beside it, and a click does nothing (AD-154). */
export function StarterTeamButton() {
  const pid = useProjectId();
  const client = useQueryClient();
  const agents = useAgents(pid);
  const [note, setNote] = useState("");
  const [tipOpen, setTipOpen] = useState(false);
  const handles = new Set(agents.data?.map((a) => a.handle));
  const complete = agents.data !== undefined && STARTER_HANDLES.every((h) => handles.has(h));
  const add = useMutation({
    mutationFn: () => api.agents.starter(pid),
    onSuccess: (created) => {
      setNote(created.length ? `Added ${created.map((a) => "@" + a.handle).join(", ")}.` : "");
      client.invalidateQueries({ queryKey: keys.agents(pid) });
      client.invalidateQueries({ queryKey: ["project", pid, "summary"] });
    },
  });
  const showTip = complete && tipOpen;
  return (
    <span className="flex items-center gap-2">
      <span role="status" className="text-xs text-muted-foreground">
        {add.isError ? (add.error as Error).message : note}
      </span>
      <span className="relative" onMouseEnter={() => setTipOpen(true)} onMouseLeave={() => setTipOpen(false)}>
        <Button
          size="sm"
          variant="outline"
          onClick={() => !complete && add.mutate()}
          onFocus={() => setTipOpen(true)}
          onBlur={() => setTipOpen(false)}
          onKeyDown={(e) => e.key === "Escape" && setTipOpen(false)}
          disabled={add.isPending}
          aria-disabled={complete || undefined}
          aria-describedby={complete ? "starter-team-tip" : undefined}
          className={complete ? "cursor-default opacity-60 hover:bg-background" : undefined}
        >
          Add starter team
        </Button>
        {complete && (
          <span
            id="starter-team-tip"
            role="tooltip"
            hidden={!showTip}
            className="absolute right-0 top-full z-10 mt-1 whitespace-nowrap rounded-md border border-border bg-surface px-2 py-1 text-xs text-foreground shadow-md"
          >
            {ALREADY_HERE}
          </span>
        )}
      </span>
    </span>
  );
}

function AgentEditor({ agent, onDone }: { agent: Agent | null; onDone: () => void }) {
  const pid = useProjectId();
  const client = useQueryClient();
  const [draft, setDraft] = useState<Draft>(agent ? toDraft(agent) : blank);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const refresh = () => {
    client.invalidateQueries({ queryKey: keys.agents(pid) });
    client.invalidateQueries({ queryKey: ["project", pid, "summary"] });
  };

  const save = useMutation({
    mutationFn: () => (agent ? api.agents.update(pid, agent.id, body(draft, agent)) : api.agents.create(pid, body(draft, null))),
    onSuccess: () => {
      refresh();
      onDone();
    },
  });
  const remove = useMutation({
    mutationFn: () => api.agents.remove(pid, agent!.id),
    onSuccess: () => {
      refresh();
      onDone();
    },
  });

  const error = save.error instanceof ApiError ? save.error : null;
  const problem = (f: keyof Draft) => error?.fieldMessage(f);
  const fields = ["name", "handle", "colour", "system_prompt", "llm_key_id", "model"] as const;
  const set = (f: keyof Draft) => (e: { target: { value: string } }) => setDraft({ ...draft, [f]: e.target.value });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  return (
    <Card className="space-y-4">
      <h2 className="font-semibold">{agent ? `Edit ${agent.name}` : "New agent"}</h2>
      <form className="space-y-3" onSubmit={onSubmit} noValidate>
        <Field id="agent-name" label="Name" error={problem("name")}>
          {(p) => <Input {...p} value={draft.name} maxLength={80} onChange={set("name")} />}
        </Field>
        <Field id="agent-handle" label="Handle" error={problem("handle")} hint="Lowercase letters, digits, - and _. Used as @handle in chat.">
          {(p) => (
            <div className="flex items-center gap-1">
              <span className="text-muted-foreground">@</span>
              <Input {...p} value={draft.handle} maxLength={33} onChange={set("handle")} />
            </div>
          )}
        </Field>
        <Field id="agent-colour" label="Colour" error={problem("colour")}>
          {(p) => (
            <div className="flex items-center gap-2">
              <Input {...p} type="color" className="h-9 w-14 p-1" value={draft.colour} onChange={set("colour")} />
              <AgentBadge agent={{ handle: draft.handle || "handle", colour: draft.colour }} />
            </div>
          )}
        </Field>
        <Field id="agent-prompt" label="Instructions" error={problem("system_prompt")} hint="What this agent does and how it answers.">
          {(p) => <Textarea {...p} rows={8} value={draft.system_prompt} onChange={set("system_prompt")} />}
        </Field>
        <ModelPicker
          agent={agent}
          keyId={draft.llm_key_id}
          model={draft.model}
          modelError={problem("model") ?? problem("llm_key_id")}
          onKey={(id) => setDraft({ ...draft, llm_key_id: id, model: id === (agent?.llm_key_id ?? null) ? (agent?.model ?? "") : "" })}
          onModel={(model) => setDraft({ ...draft, model })}
        />
        {save.error && !fields.some(problem) && <ErrorNote error={save.error} />}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={save.isPending || !draft.name.trim() || !draft.handle.trim()}>
            {agent ? "Save" : "Add agent"}
          </Button>
          <Button variant="ghost" onClick={onDone}>
            Cancel
          </Button>
          {agent && !confirmDelete && (
            <Button variant="ghost" className="ml-auto text-destructive" onClick={() => setConfirmDelete(true)}>
              Remove agent
            </Button>
          )}
          {agent && confirmDelete && (
            <span className="ml-auto flex items-center gap-2 text-sm" role="group" aria-label={`Remove ${agent.name}?`}>
              Remove @{agent.handle}?
              <Button variant="destructive" size="sm" onClick={() => remove.mutate()} disabled={remove.isPending}>
                Remove
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(false)}>
                Keep
              </Button>
            </span>
          )}
        </div>
        <ErrorNote error={remove.error} />
      </form>
    </Card>
  );
}

function keyLabel(key: LlmKey, providers: LlmProvider[] | undefined) {
  const name = providers?.find((p) => p.id === key.provider)?.name ?? key.provider;
  return `${name} · ${key.model}${key.last4 ? ` (…${key.last4})` : ""}`;
}

/** AD-159: which of your keys the agent runs on, and optionally another model for that key. */
function ModelPicker({
  agent,
  keyId,
  model,
  modelError,
  onKey,
  onModel,
}: {
  agent: Agent | null;
  keyId: number | null;
  model: string;
  modelError?: string;
  onKey: (id: number | null) => void;
  onModel: (model: string) => void;
}) {
  const llmKeys = useQuery({ queryKey: keysKey, queryFn: api.keys.list });
  const providers = useQuery({ queryKey: providersKey, queryFn: api.keys.providers });
  const chosen = llmKeys.data?.find((k) => k.id === keyId);
  const free = chosen ? (providers.data?.find((p) => p.id === chosen.provider)?.free ?? false) : null;
  const projectsModel = agent?.runs_on?.source === "project" ? agent.runs_on : null;
  const projectLabel = projectsModel ? `Project's key · ${projectsModel.model}` : "Project's key";
  // A key the agent uses but you can't see (another owner's) still shows, so saving doesn't drop it by accident.
  const unknownKey = keyId !== null && llmKeys.data !== undefined && !chosen;

  return (
    <div className="space-y-3 rounded-md border border-border p-3">
      <Field
        id="agent-key"
        label="Model"
        hint={
          keyId === null
            ? "Runs on the project's key and model. Pick one of your keys to give this agent its own."
            : free
              ? "Free: runs on your own computer, so these runs cost nothing."
              : "Paid: each run is charged to this key."
        }
      >
        {(p) => (
          <Select
            {...p}
            value={keyId === null ? "" : String(keyId)}
            onChange={(e) => onKey(e.target.value === "" ? null : Number(e.target.value))}
          >
            <option value="">{projectLabel}</option>
            {llmKeys.data?.map((k) => (
              <option key={k.id} value={k.id}>
                {keyLabel(k, providers.data)}
              </option>
            ))}
            {unknownKey && <option value={keyId}>Another member's key</option>}
          </Select>
        )}
      </Field>
      {keyId !== null && (
        <Field
          id="agent-model"
          label="Model name"
          error={modelError}
          hint={`Leave empty to use this key's model${chosen ? ` (${chosen.model})` : ""}.`}
        >
          {(p) => (
            <Input
              {...p}
              value={model}
              maxLength={120}
              placeholder={chosen?.model}
              onChange={(e) => onModel(e.target.value)}
            />
          )}
        </Field>
      )}
    </div>
  );
}
