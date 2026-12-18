import { useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import type { Agent, FlowInput, WorkflowStep } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { idProblem, INPUT_NAME, runOrder, stepLabel, typeLabel, type Draft, type DraftAction } from "./draft";

/**
 * The side panel (AD-53): the chosen step's settings, or the workflow's inputs when no step is chosen.
 * Every change shows on the canvas straight away.
 */
export function StepPanel({
  draft,
  dispatch,
  selected,
  agents,
  onClose,
  onRenamed,
}: {
  draft: Draft;
  dispatch: (action: DraftAction) => void;
  selected: string | null;
  agents: Agent[];
  onClose: () => void;
  onRenamed: (to: string) => void;
}) {
  const step = draft.steps.find((s) => s.id === selected);
  return (
    <aside aria-label={step ? `Settings for ${stepLabel(step)}` : "Workflow inputs"} className="w-80 shrink-0 space-y-4 overflow-auto rounded-md border border-border bg-surface p-4">
      {step ? (
        <StepSettings key={step.id} draft={draft} step={step} dispatch={dispatch} agents={agents} onClose={onClose} onRenamed={onRenamed} />
      ) : (
        <InputsEditor inputs={draft.inputs} onChange={(inputs) => dispatch({ type: "inputs", inputs })} />
      )}
    </aside>
  );
}

function References({ draft, step }: { draft: Draft; step: WorkflowStep }) {
  const order = runOrder(draft);
  const earlier = order.slice(0, order.indexOf(step.id));
  const refs = ["{{previous}}", ...draft.inputs.map((i) => `{{inputs.${i.name}}}`), ...earlier.map((id) => `{{steps.${id}}}`)];
  return (
    <div className="text-xs text-muted-foreground">
      <p>You can use:</p>
      <ul aria-label="References you can use" className="mt-1 flex flex-wrap gap-1">
        {refs.map((r) => (
          <li key={r} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground">
            {r}
          </li>
        ))}
      </ul>
    </div>
  );
}

function StepSettings({
  draft,
  step,
  dispatch,
  agents,
  onClose,
  onRenamed,
}: {
  draft: Draft;
  step: WorkflowStep;
  dispatch: (action: DraftAction) => void;
  agents: Agent[];
  onClose: () => void;
  onRenamed: (to: string) => void;
}) {
  const [id, setId] = useState(step.id);
  const problem = idProblem(draft, step.id, id);
  const update = (patch: Partial<WorkflowStep>) => dispatch({ type: "update", id: step.id, patch });
  const commitId = () => {
    if (id === step.id || problem) return;
    dispatch({ type: "rename", id: step.id, to: id });
    onRenamed(id);
  };
  const known = agents.some((a) => a.handle === (step.type === "agent" ? step.agent : ""));

  return (
    <>
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">{typeLabel[step.type]} step</h2>
        <Button size="icon" variant="ghost" aria-label="Close step settings" onClick={onClose}>
          <X className="size-4" aria-hidden="true" />
        </Button>
      </div>
      <Field id="step-name" label="Label" hint="Shown on the canvas. Optional.">
        {(props) => <Input {...props} value={step.name ?? ""} maxLength={80} onChange={(e) => update({ name: e.target.value })} />}
      </Field>
      <Field id="step-id" label="Step id" hint="Later steps use this step's output as {{steps.id}}. Saved when you leave the box." error={problem || undefined}>
        {(props) => (
          <Input
            {...props}
            value={id}
            onChange={(e) => setId(e.target.value)}
            onBlur={commitId}
            onKeyDown={(e) => {
              if (e.key === "Enter") commitId();
            }}
          />
        )}
      </Field>

      {step.type === "agent" && (
        <>
          <Field id="step-agent" label="Agent" error={known ? undefined : `@${step.agent} isn't in this project.`}>
            {(props) => (
              <Select {...props} value={known ? step.agent : ""} onChange={(e) => update({ agent: e.target.value })}>
                {!known && <option value="">Pick an agent</option>}
                {agents.map((a) => (
                  <option key={a.id} value={a.handle}>
                    @{a.handle} ({a.name})
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field id="step-prompt" label="What to ask">
            {(props) => <Textarea {...props} rows={6} value={step.prompt} onChange={(e) => update({ prompt: e.target.value })} />}
          </Field>
        </>
      )}

      {step.type === "webhook" && (
        <>
          <Field id="step-url" label="Webhook address" hint="An https address on your flow allowlist.">
            {(props) => <Input {...props} type="url" value={step.url} onChange={(e) => update({ url: e.target.value })} />}
          </Field>
          <Field id="step-body" label="Text to send">
            {(props) => <Textarea {...props} rows={4} value={step.body ?? ""} onChange={(e) => update({ body: e.target.value })} />}
          </Field>
        </>
      )}

      {step.type === "approval" && (
        <Field id="step-message" label="What to ask you to approve">
          {(props) => <Textarea {...props} rows={4} value={step.message} onChange={(e) => update({ message: e.target.value })} />}
        </Field>
      )}

      {step.type !== "approval" && (
        <Field id="step-retries" label="Tries again if it fails" hint="Up to 3 extra tries.">
          {(props) => (
            <Select {...props} value={String(step.retries ?? 0)} onChange={(e) => update({ retries: Number(e.target.value) })}>
              {[0, 1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  {n === 0 ? "No" : n === 1 ? "Once" : `${n} times`}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      <References draft={draft} step={step} />
      <Button variant="outline" size="sm" className="text-destructive" onClick={() => dispatch({ type: "remove", id: step.id })}>
        <Trash2 className="size-4" aria-hidden="true" />
        Delete this step
      </Button>
    </>
  );
}

function InputsEditor({ inputs, onChange }: { inputs: FlowInput[]; onChange: (inputs: FlowInput[]) => void }) {
  const set = (n: number, patch: Partial<FlowInput>) => onChange(inputs.map((i, k) => (k === n ? { ...i, ...patch } : i)));
  const free = () => {
    for (let n = 1; ; n++) if (!inputs.some((i) => i.name === `input_${n}`)) return `input_${n}`;
  };
  return (
    <>
      <div>
        <h2 className="text-sm font-semibold">Workflow inputs</h2>
        <p className="text-xs text-muted-foreground">
          What someone gives when they run it, one line each in chat, like <span className="font-mono">topic: tea</span>. Pick a step on the canvas to change it.
        </p>
      </div>
      {inputs.length === 0 && <p className="text-sm text-muted-foreground">No inputs.</p>}
      <ol className="space-y-3">
        {inputs.map((input, n) => {
          const clash = inputs.some((other, k) => k !== n && other.name === input.name);
          const error = !INPUT_NAME.test(input.name)
            ? "Start with a letter; use lower case letters, numbers and _."
            : clash
              ? "Each input needs its own name."
              : undefined;
          return (
            <li key={n} aria-label={`Input ${n + 1}`} className="space-y-2 rounded-md border border-border p-3">
              <Field id={`input-${n}-name`} label="Name" error={error}>
                {(props) => <Input {...props} value={input.name} onChange={(e) => set(n, { name: e.target.value })} />}
              </Field>
              <Field id={`input-${n}-description`} label="Description">
                {(props) => <Input {...props} value={input.description} onChange={(e) => set(n, { description: e.target.value })} />}
              </Field>
              <div className="flex items-center justify-between">
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={input.required} onChange={(e) => set(n, { required: e.target.checked })} />
                  Required
                </label>
                <Button size="sm" variant="ghost" onClick={() => onChange(inputs.filter((_, k) => k !== n))}>
                  Remove
                </Button>
              </div>
            </li>
          );
        })}
      </ol>
      <Button size="sm" variant="outline" disabled={inputs.length >= 10} onClick={() => onChange([...inputs, { name: free(), description: "", required: true }])}>
        <Plus className="size-4" aria-hidden="true" />
        Add an input
      </Button>
    </>
  );
}
