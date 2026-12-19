import { useState } from "react";
import { Link } from "react-router-dom";
import { Play, X } from "lucide-react";
import type { FlowInput, WorkflowRunDetail } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, ErrorNote } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/input";
import { isActive, runStatusText } from "./runs";
import { statusClass, StepResults } from "./StepResults";


/**
 * Test run (AD-55): run the draft with sample inputs and see what each step gave back. The builder marks the
 * steps on the canvas from the same run.
 */
export function TestRunPanel({
  inputs,
  run,
  running,
  error,
  stale,
  stepNames,
  onRun,
  onClose,
}: {
  inputs: FlowInput[];
  run: WorkflowRunDetail | undefined;
  running: boolean;
  error: unknown;
  stale: boolean;
  stepNames: Record<string, string>;
  onRun: (values: Record<string, string>) => void;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const missing = inputs.filter((i) => i.required && !values[i.name]?.trim());
  return (
    <>
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">Test run</h2>
        <Button size="icon" variant="ghost" aria-label="Close test run" onClick={onClose}>
          <X className="size-4" aria-hidden="true" />
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">
        Runs the draft as it is now, saving it first. Agent steps use your project's key and count toward the daily limit. Webhooks are really called.
      </p>
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          const sent = Object.fromEntries(inputs.map((i) => [i.name, values[i.name]?.trim() ?? ""]).filter(([, v]) => v));
          onRun(sent);
        }}
      >
        {inputs.map((input) => (
          <Field key={input.name} id={`test-${input.name}`} label={input.name + (input.required ? "" : " (optional)")} hint={input.description || undefined}>
            {(props) => <Input {...props} value={values[input.name] ?? ""} onChange={(e) => setValues({ ...values, [input.name]: e.target.value })} />}
          </Field>
        ))}
        <Button type="submit" disabled={running || missing.length > 0}>
          <Play className="size-4" aria-hidden="true" />
          {running ? "Running…" : run ? "Run again" : "Run test"}
        </Button>
      </form>
      <ErrorNote error={error} />
      {run && (
        <section aria-label="Test result" className="space-y-3">
          <div className="flex items-center gap-2">
            <Badge className={statusClass[run.status]}>{runStatusText[run.status]}</Badge>
            {isActive(run) && <span className="text-xs text-muted-foreground">Checking again every few seconds.</span>}
          </div>
          {stale && <p className="text-xs text-muted-foreground">You've changed the workflow since this test ran.</p>}
          {run.status === "waiting" && (
            <p className="text-sm">
              It's waiting for your answer on{" "}
              <Link to="/approvals" className="underline">
                Approvals
              </Link>
              , and carries on once you decide.
            </p>
          )}
          {run.status === "failed" && run.error && <p className="text-sm text-destructive">{run.error}</p>}
          <StepResults run={run} stepNames={stepNames} />
          {run.status === "done" && run.output && (
            <div>
              <p className="text-xs font-medium">Final output</p>
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-muted p-2 font-mono text-[11px]">{run.output}</pre>
            </div>
          )}
        </section>
      )}
    </>
  );
}
