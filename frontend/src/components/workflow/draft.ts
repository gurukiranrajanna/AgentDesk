import type { FlowInput, WorkflowDefinition, WorkflowStep, WorkflowStepType } from "@/lib/types";

/** The builder's working copy of a workflow: its steps, where they are drawn and the arrows between them. */
export interface Draft {
  inputs: FlowInput[];
  steps: WorkflowStep[];
  positions: Record<string, { x: number; y: number }>;
  edges: [string, string][];
}

export const NODE_WIDTH = 208;
export const NODE_HEIGHT = 96;
const GAP = 56;
const START = { x: 40, y: 80 };

export type DraftAction =
  | { type: "reset"; draft: Draft }
  | { type: "add"; stepType: WorkflowStepType; agent?: string }
  | { type: "move"; id: string; x: number; y: number }
  | { type: "connect"; from: string; to: string }
  | { type: "disconnect"; from: string; to: string }
  | { type: "remove"; id: string }
  | { type: "update"; id: string; patch: Partial<WorkflowStep> }
  | { type: "rename"; id: string; to: string }
  | { type: "inputs"; inputs: FlowInput[] };

export const STEP_ID = /^[a-z][a-z0-9_]{0,31}$/;
export const INPUT_NAME = /^[a-z][a-z0-9_]{0,31}$/;

/** Why a step can't take this id, or "" if it can (AD-53). */
export function idProblem(draft: Draft, id: string, to: string): string {
  if (!STEP_ID.test(to)) return "Start with a letter; use lower case letters, numbers and _ (up to 32).";
  if (to !== id && draft.steps.some((s) => s.id === to)) return `Another step is called ${to}.`;
  return "";
}

/** A step's text with every {{steps.from}} pointing at {{steps.to}} instead. */
function renameRefs(text: string, from: string, to: string): string {
  return text.replace(new RegExp(`\\{\\{\\s*steps\\.${from}\\s*\\}\\}`, "g"), `{{steps.${to}}}`);
}

function renameInStep(step: WorkflowStep, from: string, to: string): WorkflowStep {
  if (step.type === "agent") return { ...step, prompt: renameRefs(step.prompt, from, to) };
  if (step.type === "webhook") return { ...step, body: renameRefs(step.body ?? "", from, to) };
  return { ...step, message: renameRefs(step.message, from, to) };
}

export const typeLabel: Record<WorkflowStepType, string> = { agent: "Agent", webhook: "Webhook", approval: "Approval" };

/** The builder's copy of a saved definition. A definition made without the builder is laid out in a row. */
export function fromDefinition(definition: WorkflowDefinition): Draft {
  const steps = definition.steps;
  const layout = definition.layout;
  const positions: Draft["positions"] = {};
  steps.forEach((s, n) => {
    positions[s.id] = layout?.positions[s.id] ?? { x: START.x + n * (NODE_WIDTH + GAP), y: START.y };
  });
  const edges: Draft["edges"] = layout
    ? layout.edges.map(([a, b]) => [a, b])
    : steps.slice(1).map((s, n) => [steps[n].id, s.id]);
  return { inputs: definition.inputs, steps, positions, edges };
}

/** The steps in the order the arrows give: each chain from its start, then any steps the arrows don't reach. */
export function runOrder(draft: Pick<Draft, "steps" | "edges">): string[] {
  const ids = draft.steps.map((s) => s.id);
  const next = new Map<string, string>();
  const incoming = new Set<string>();
  for (const [a, b] of draft.edges) {
    if (!next.has(a)) next.set(a, b);
    incoming.add(b);
  }
  const order: string[] = [];
  const seen = new Set<string>();
  for (const id of ids) {
    if (incoming.has(id)) continue;
    for (let at: string | undefined = id; at && !seen.has(at); at = next.get(at)) {
      seen.add(at);
      order.push(at);
    }
  }
  return [...order, ...ids.filter((id) => !seen.has(id))];
}

/** What the API saves: steps in run order, with the layout. */
export function toDefinition(draft: Draft): WorkflowDefinition {
  const byId = new Map(draft.steps.map((s) => [s.id, s]));
  return {
    inputs: draft.inputs,
    steps: runOrder(draft).map((id) => byId.get(id)!),
    layout: { positions: draft.positions, edges: draft.edges },
  };
}

function freeId(type: WorkflowStepType, taken: Set<string>): string {
  for (let n = 1; ; n++) if (!taken.has(`${type}_${n}`)) return `${type}_${n}`;
}

/** A new step with fields that save; the panel (AD-53) is where they're made real. */
export function newStep(type: WorkflowStepType, id: string, agent = "agent"): WorkflowStep {
  if (type === "agent") return { id, type, agent, prompt: "{{previous}}", retries: 0 };
  if (type === "webhook") return { id, type, url: "https://example.com/webhook", body: "{{previous}}", retries: 0 };
  return { id, type, message: "Carry on with this workflow?\n\n{{previous}}" };
}

/** The step a new step should follow: the end of the last chain, if it ends (a loop has no end). */
function tail(draft: Draft): string | undefined {
  const order = runOrder(draft);
  const last = order[order.length - 1];
  const hasNext = new Set(draft.edges.map(([a]) => a));
  return last && !hasNext.has(last) ? last : undefined;
}

export function reduceDraft(draft: Draft, action: DraftAction): Draft {
  switch (action.type) {
    case "reset":
      return action.draft;
    case "add": {
      const id = freeId(action.stepType, new Set(draft.steps.map((s) => s.id)));
      const after = tail(draft);
      const at = after ? draft.positions[after] : undefined;
      const position = at ? { x: at.x + NODE_WIDTH + GAP, y: at.y } : START;
      return {
        ...draft,
        steps: [...draft.steps, newStep(action.stepType, id, action.agent)],
        positions: { ...draft.positions, [id]: position },
        edges: after ? [...draft.edges, [after, id]] : draft.edges,
      };
    }
    case "move":
      return { ...draft, positions: { ...draft.positions, [action.id]: { x: Math.max(0, action.x), y: Math.max(0, action.y) } } };
    case "connect": {
      if (action.from === action.to) return draft;
      // A step runs one step next and follows one step, so a new arrow replaces the ones it would double.
      const kept = draft.edges.filter(([a, b]) => a !== action.from && b !== action.to);
      return { ...draft, edges: [...kept, [action.from, action.to]] };
    }
    case "disconnect":
      return { ...draft, edges: draft.edges.filter(([a, b]) => !(a === action.from && b === action.to)) };
    case "remove": {
      const positions = Object.fromEntries(Object.entries(draft.positions).filter(([id]) => id !== action.id));
      const before = draft.edges.find(([, b]) => b === action.id)?.[0];
      const after = draft.edges.find(([a]) => a === action.id)?.[1];
      const edges = draft.edges.filter(([a, b]) => a !== action.id && b !== action.id);
      // Taking a step out of the middle of a chain joins the steps either side.
      if (before && after && before !== after) edges.push([before, after]);
      return { ...draft, steps: draft.steps.filter((s) => s.id !== action.id), positions, edges };
    }
    case "update":
      return {
        ...draft,
        steps: draft.steps.map((s) => (s.id === action.id ? ({ ...s, ...action.patch, id: s.id, type: s.type } as WorkflowStep) : s)),
      };
    case "rename": {
      const { id, to } = action;
      if (id === to || idProblem(draft, id, to)) return draft;
      const swap = (x: string) => (x === id ? to : x);
      return {
        ...draft,
        steps: draft.steps.map((s) => renameInStep(s.id === id ? { ...s, id: to } : s, id, to)),
        positions: Object.fromEntries(Object.entries(draft.positions).map(([k, v]) => [swap(k), v])),
        edges: draft.edges.map(([a, b]) => [swap(a), swap(b)]),
      };
    }
    case "inputs":
      return { ...draft, inputs: action.inputs };
  }
}

export function stepLabel(step: WorkflowStep): string {
  return step.name || step.id;
}

export function stepSummary(step: WorkflowStep): string {
  if (step.type === "agent") return `Asks @${step.agent}`;
  if (step.type === "webhook") {
    try {
      return `Calls ${new URL(step.url).host || "a webhook"}`;
    } catch {
      return "Calls a webhook";
    }
  }
  return "Waits for your approval";
}
