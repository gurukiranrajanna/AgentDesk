import type { WorkflowRunDetail, WorkflowStepRun } from "@/lib/types";
import type { StepMark } from "./Canvas";

/** Each step's last attempt in a run, in run order. Earlier attempts were retried. */
export function latestAttempts(run: WorkflowRunDetail): WorkflowStepRun[] {
  const last = new Map<number, WorkflowStepRun>();
  for (const s of run.steps) {
    const seen = last.get(s.position);
    if (!seen || s.attempt > seen.attempt) last.set(s.position, s);
  }
  return [...last.values()].sort((a, b) => a.position - b.position);
}

/** How a run's steps show on the canvas: the failed one in red, finished ones in green. */
export function runMarks(run: WorkflowRunDetail | undefined): Record<string, StepMark> {
  if (!run) return {};
  const marks: Record<string, StepMark> = {};
  for (const s of latestAttempts(run)) {
    if (s.status === "failed") marks[s.step_id] = "failed";
    if (s.status === "done") marks[s.step_id] = "done";
  }
  return marks;
}

export const runStatusText: Record<WorkflowRunDetail["status"], string> = {
  running: "Running",
  waiting: "Waiting for approval",
  done: "Finished",
  failed: "Failed",
};

export const stepStatusText: Record<WorkflowRunDetail["status"], string> = {
  running: "Running",
  waiting: "Waiting for approval",
  done: "Done",
  failed: "Failed",
};

/** Whether a run can still change, so it's worth looking again. */
export const isActive = (run: { status: string }) => run.status === "running" || run.status === "waiting";
