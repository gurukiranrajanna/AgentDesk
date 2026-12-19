import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Bot, CircleCheck, Globe, Trash2, X } from "lucide-react";
import type { WorkflowStep, WorkflowStepType } from "@/lib/types";
import { cn } from "@/lib/utils";
import { NODE_HEIGHT, NODE_WIDTH, stepLabel, stepSummary, typeLabel, type Draft, type DraftAction } from "./draft";

const icons: Record<WorkflowStepType, typeof Bot> = { agent: Bot, webhook: Globe, approval: CircleCheck };
const STEP_KEYS: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
const NUDGE = 16;

export type StepMark = "failed" | "done" | "problem";
const markText: Record<StepMark, string> = { failed: "Failed", done: "Done", problem: "Needs fixing" };

/**
 * The workflow drawn as boxes and arrows (AD-52). Drag a step by its title, or focus it and use the arrow keys.
 * Press a step's right-hand dot, then another step's left-hand dot, to draw an arrow between them.
 */
export function Canvas({
  draft,
  dispatch,
  selected,
  onSelect,
  marks = {},
}: {
  draft: Draft;
  dispatch: (action: DraftAction) => void;
  selected: string | null;
  onSelect: (id: string | null) => void;
  marks?: Record<string, StepMark>;
}) {
  const [connecting, setConnecting] = useState<string | null>(null);
  const width = Math.max(900, ...Object.values(draft.positions).map((p) => p.x + NODE_WIDTH + 80));
  const height = Math.max(360, ...Object.values(draft.positions).map((p) => p.y + NODE_HEIGHT + 80));
  const byId = new Map(draft.steps.map((s) => [s.id, s]));

  return (
    <div
      className="relative min-h-0 flex-1 overflow-auto rounded-md border border-border bg-[radial-gradient(circle,var(--color-border)_1px,transparent_1px)] [background-size:20px_20px]"
      onKeyDown={(e) => e.key === "Escape" && setConnecting(null)}
    >
      <div role="group" aria-label="Workflow canvas" className="relative" style={{ width, height }} onClick={() => onSelect(null)}>
        <svg aria-hidden="true" className="pointer-events-none absolute inset-0" width={width} height={height}>
          <defs>
            <marker id="wf-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0,0 L10,5 L0,10 z" className="fill-muted-foreground" />
            </marker>
          </defs>
          {draft.edges.map(([a, b]) => {
            const { d } = edgePath(draft, a, b);
            return <path key={`${a}-${b}`} d={d} fill="none" className="stroke-muted-foreground" strokeWidth={2} markerEnd="url(#wf-arrow)" />;
          })}
        </svg>
        {draft.edges.map(([a, b]) => {
          const { mid } = edgePath(draft, a, b);
          const from = byId.get(a);
          const to = byId.get(b);
          if (!from || !to) return null;
          return (
            <button
              key={`x-${a}-${b}`}
              type="button"
              aria-label={`Remove arrow from ${stepLabel(from)} to ${stepLabel(to)}`}
              className="absolute flex size-5 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-border bg-surface text-muted-foreground opacity-40 hover:text-destructive hover:opacity-100 focus-visible:opacity-100"
              style={{ left: mid.x, top: mid.y }}
              onClick={(e) => {
                e.stopPropagation();
                dispatch({ type: "disconnect", from: a, to: b });
              }}
            >
              <X className="size-3" aria-hidden="true" />
            </button>
          );
        })}
        {draft.steps.map((step) => (
          <Node
            key={step.id}
            step={step}
            position={draft.positions[step.id] ?? { x: 0, y: 0 }}
            selected={selected === step.id}
            mark={marks[step.id]}
            connecting={connecting}
            dispatch={dispatch}
            onSelect={() => onSelect(step.id)}
            onStartArrow={() => setConnecting(connecting === step.id ? null : step.id)}
            onEndArrow={() => {
              if (connecting && connecting !== step.id) dispatch({ type: "connect", from: connecting, to: step.id });
              setConnecting(null);
            }}
          />
        ))}
      </div>
      {connecting && (
        <p role="status" className="sticky bottom-2 left-2 m-2 inline-block rounded-md bg-surface px-3 py-1.5 text-xs shadow">
          Now press the left-hand dot of the step that should run after {stepLabel(byId.get(connecting)!)}. Esc cancels.
        </p>
      )}
    </div>
  );
}

function edgePath(draft: Draft, a: string, b: string) {
  const p = draft.positions[a] ?? { x: 0, y: 0 };
  const q = draft.positions[b] ?? { x: 0, y: 0 };
  const x1 = p.x + NODE_WIDTH;
  const y1 = p.y + NODE_HEIGHT / 2;
  const x2 = q.x;
  const y2 = q.y + NODE_HEIGHT / 2;
  const bend = Math.max(40, Math.abs(x2 - x1) / 2);
  return { d: `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`, mid: { x: (x1 + x2) / 2, y: (y1 + y2) / 2 } };
}

function Node({
  step,
  position,
  selected,
  mark,
  connecting,
  dispatch,
  onSelect,
  onStartArrow,
  onEndArrow,
}: {
  step: WorkflowStep;
  position: { x: number; y: number };
  selected: boolean;
  mark?: StepMark;
  connecting: string | null;
  dispatch: (action: DraftAction) => void;
  onSelect: () => void;
  onStartArrow: () => void;
  onEndArrow: () => void;
}) {
  const drag = useRef<{ px: number; py: number; x: number; y: number } | null>(null);
  const Icon = icons[step.type];
  const label = stepLabel(step);

  const down = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = { px: e.clientX, py: e.clientY, x: position.x, y: position.y };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (d) dispatch({ type: "move", id: step.id, x: d.x + e.clientX - d.px, y: d.y + e.clientY - d.py });
  };
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    const dir = STEP_KEYS[e.key];
    if (dir && e.target === e.currentTarget) {
      e.preventDefault();
      dispatch({ type: "move", id: step.id, x: position.x + dir[0] * NUDGE, y: position.y + dir[1] * NUDGE });
    }
  };

  return (
    <div
      role="group"
      aria-label={`${typeLabel[step.type]} step ${label}`}
      aria-current={selected ? "true" : undefined}
      data-mark={mark}
      tabIndex={0}
      className={cn(
        "absolute flex flex-col rounded-lg border bg-surface shadow-sm outline-none focus-visible:ring-2 focus-visible:ring-primary",
        selected ? "border-primary" : "border-border",
        mark === "failed" && "border-destructive ring-2 ring-destructive/40",
        mark === "problem" && "border-warning",
        mark === "done" && "border-success",
      )}
      style={{ left: position.x, top: position.y, width: NODE_WIDTH, height: NODE_HEIGHT }}
      onClick={(e) => {
        e.stopPropagation();
        onSelect();
      }}
      onKeyDown={keys}
    >
      <div
        className="flex cursor-grab touch-none items-center gap-2 border-b border-border px-3 py-2 active:cursor-grabbing"
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        <Icon className="size-4 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{label}</span>
        <button
          type="button"
          aria-label={`Delete step ${label}`}
          className="text-muted-foreground hover:text-destructive"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => {
            e.stopPropagation();
            dispatch({ type: "remove", id: step.id });
          }}
        >
          <Trash2 className="size-3.5" aria-hidden="true" />
        </button>
      </div>
      <p className="truncate px-3 py-2 text-xs text-muted-foreground">
        {mark && <span className="sr-only">{markText[mark]}. </span>}
        {stepSummary(step)}
      </p>
      <button
        type="button"
        aria-label={`Arrow into ${label}`}
        disabled={!connecting || connecting === step.id}
        className={cn(
          "absolute top-1/2 -left-2 size-4 -translate-y-1/2 rounded-full border-2 border-muted-foreground bg-surface disabled:opacity-60",
          connecting && connecting !== step.id && "border-primary bg-primary",
        )}
        onClick={(e) => {
          e.stopPropagation();
          onEndArrow();
        }}
      />
      <button
        type="button"
        aria-label={`Arrow out of ${label}`}
        aria-pressed={connecting === step.id}
        className={cn(
          "absolute top-1/2 -right-2 size-4 -translate-y-1/2 rounded-full border-2 border-muted-foreground bg-surface",
          connecting === step.id && "border-primary bg-primary",
        )}
        onClick={(e) => {
          e.stopPropagation();
          onStartArrow();
        }}
      />
    </div>
  );
}
