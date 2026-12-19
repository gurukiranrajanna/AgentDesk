import { RotateCcw } from "lucide-react";
import type { WorkflowRunDetail, WorkflowStepRun } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { latestAttempts, stepStatusText } from "./runs";

export const statusClass: Record<string, string> = {
  done: "bg-success/15 text-success",
  failed: "bg-destructive/15 text-destructive",
  waiting: "bg-warning/15 text-warning",
  running: "",
};

/** Each step's last try in a run (AD-55, AD-113), with a retry button on the failed step when one is offered. */
export function StepResults({
  run,
  stepNames = {},
  onRetry,
  retrying = false,
}: {
  run: WorkflowRunDetail;
  stepNames?: Record<string, string>;
  onRetry?: (step: WorkflowStepRun) => void;
  retrying?: boolean;
}) {
  const steps = latestAttempts(run);
  if (steps.length === 0) return <p className="text-sm text-muted-foreground">No steps ran.</p>;
  return (
    <ol aria-label="Step results" className="space-y-2">
      {steps.map((s) => {
        const name = stepNames[s.step_id] ?? s.step_id;
        return (
          <li key={s.position} aria-label={name} className={cn("rounded-md border p-2 text-xs", s.status === "failed" ? "border-destructive" : "border-border")}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{name}</span>
              <Badge className={statusClass[s.status]}>{stepStatusText[s.status]}</Badge>
              {s.attempt > 1 && <span className="text-muted-foreground">try {s.attempt}</span>}
              {onRetry && s.status === "failed" && run.status === "failed" && (
                <Button size="sm" variant="outline" className="ml-auto" disabled={retrying} onClick={() => onRetry(s)}>
                  <RotateCcw className="size-3.5" aria-hidden="true" />
                  {retrying ? "Retrying…" : "Retry from this step"}
                </Button>
              )}
            </div>
            {s.error && <p className="mt-1 text-destructive">{s.error}</p>}
            {s.output && <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px]">{s.output}</pre>}
          </li>
        );
      })}
    </ol>
  );
}
