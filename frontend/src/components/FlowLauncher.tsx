import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Workflow, X } from "lucide-react";
import { api } from "@/lib/api";
import type { Flow } from "@/lib/types";
import { Button } from "./ui/button";
import { ErrorNote } from "./ui/card";
import { Field, Input } from "./ui/input";

export const flowsKey = (pid: number) => ["project", pid, "flows"] as const;

export function useFlows(pid: number) {
  return useQuery({ queryKey: flowsKey(pid), queryFn: () => api.flows.list(pid) });
}

/** The chat message that starts a flow: its @flow:name, then one "name: value" line per input (AD-120). */
export function flowMessage(flow: Flow, values: Record<string, string>): string {
  const lines = flow.inputs
    .map((i) => [i.name, (values[i.name] ?? "").replace(/\s*\n\s*/g, " ").trim()] as const)
    .filter(([, v]) => v)
    .map(([n, v]) => `${n}: ${v}`);
  return [flow.handle, ...lines].join("\n");
}

/** Pick a flow, fill in what it needs, and start it from the chat (AD-104). */
export function FlowLauncher({ pid, busy, onStart }: { pid: number; busy: boolean; onStart: (content: string) => void }) {
  const flows = useFlows(pid);
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<Flow | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});

  const close = () => {
    setOpen(false);
    setChosen(null);
    setValues({});
  };
  const start = (flow: Flow, v: Record<string, string>) => {
    onStart(flowMessage(flow, v));
    close();
  };
  const pick = (flow: Flow) => {
    if (flow.inputs.length === 0) start(flow, {});
    else setChosen(flow);
  };
  const missing = chosen?.inputs.filter((i) => i.required && !values[i.name]?.trim()) ?? [];
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (chosen && missing.length === 0) start(chosen, values);
  };

  if (!open) {
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)} aria-expanded={false}>
        <Workflow className="size-4" /> Run a flow
      </Button>
    );
  }

  return (
    <div role="region" aria-label="Run a flow" className="space-y-2 rounded-md border border-border p-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-medium">{chosen ? chosen.handle : "Run a flow"}</h3>
        <Button variant="ghost" size="icon" aria-label="Close" onClick={close}>
          <X className="size-4" />
        </Button>
      </div>
      <ErrorNote error={flows.error} />
      {!chosen && flows.data?.length === 0 && (
        <p className="text-sm text-muted-foreground">This project has no flows that can run yet.</p>
      )}
      {!chosen && (
        <ul className="space-y-1">
          {flows.data?.map((f) => (
            <li key={f.id}>
              <button
                type="button"
                className="w-full rounded-md p-2 text-left hover:bg-muted disabled:opacity-50"
                onClick={() => pick(f)}
                disabled={busy}
              >
                <span className="font-mono text-sm">{f.handle}</span>
                {f.description && <span className="block text-xs text-muted-foreground">{f.description}</span>}
                {f.needs_approval && <span className="block text-xs text-muted-foreground">Waits for your approval before it runs.</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {chosen && (
        <form onSubmit={onSubmit} className="space-y-2">
          {chosen.inputs.map((input) => (
            <Field
              key={input.name}
              id={`flow-input-${input.name}`}
              label={input.required ? input.name : `${input.name} (optional)`}
              hint={input.description || undefined}
            >
              {(p) => (
                <Input
                  {...p}
                  value={values[input.name] ?? ""}
                  onChange={(e) => setValues({ ...values, [input.name]: e.target.value })}
                />
              )}
            </Field>
          ))}
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={missing.length > 0 || busy}>
              Start {chosen.handle}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setChosen(null)}>
              Back
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
