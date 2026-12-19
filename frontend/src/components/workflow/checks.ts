import type { WorkflowStep } from "@/lib/types";
import { runOrder, type Draft } from "./draft";

/** Something that stops a draft from being published (AD-56), and the steps it is about. */
export interface DraftProblem {
  steps: string[];
  message: string;
}

// The same references the engine fills in: {{inputs.name}}, {{steps.id}} or {{previous}}.
const REF = /\{\{\s*(?:(inputs|steps)\.([a-z][a-z0-9_]*)|previous)\s*\}\}/g;

function texts(step: WorkflowStep): string[] {
  if (step.type === "agent") return [step.prompt];
  if (step.type === "webhook") return [step.url, step.body ?? ""];
  return [step.message];
}

/** The steps of one loop in the arrows, in order, or an empty list. */
export function findLoop(edges: [string, string][]): string[] {
  const after = new Map<string, string[]>();
  for (const [a, b] of edges) after.set(a, [...(after.get(a) ?? []), b]);
  const state = new Map<string, 1 | 2>();
  const path: string[] = [];
  const visit = (node: string): string[] => {
    state.set(node, 1);
    path.push(node);
    for (const next of after.get(node) ?? []) {
      if (state.get(next) === 1) return path.slice(path.indexOf(next));
      if (!state.has(next)) {
        const found = visit(next);
        if (found.length) return found;
      }
    }
    state.set(node, 2);
    path.pop();
    return [];
  };
  for (const node of after.keys()) {
    if (!state.has(node)) {
      const found = visit(node);
      if (found.length) return found;
    }
  }
  return [];
}

/**
 * What would stop this draft from publishing, checked as you build (AD-56): references to inputs that don't exist
 * or to steps that haven't run yet, agents that aren't in the project, loops, and steps left out of the line.
 * The server checks the same things, and the webhook hosts, when you publish.
 */
export function checkDraft(draft: Draft, agents?: string[]): DraftProblem[] {
  const problems: DraftProblem[] = [];
  const byId = new Map(draft.steps.map((s) => [s.id, s]));
  const inputs = new Set(draft.inputs.map((i) => i.name));
  const earlier = new Set<string>();
  runOrder(draft).forEach((id, n) => {
    const step = byId.get(id)!;
    const name = `Step ${n + 1} (${id})`;
    for (const text of texts(step)) {
      for (const [, kind, ref] of text.matchAll(REF)) {
        if (kind === "inputs" && !inputs.has(ref))
          problems.push({ steps: [id], message: `${name} uses {{inputs.${ref}}}, but there's no input called ${ref}.` });
        if (kind === "steps" && !earlier.has(ref))
          problems.push({
            steps: [id],
            message: ref === id ? `${name} can't use its own output.` : `${name} uses {{steps.${ref}}}, but only earlier steps can be used.`,
          });
      }
    }
    if (step.type === "agent" && agents && !agents.includes(step.agent))
      problems.push({ steps: [id], message: `${name} asks @${step.agent}, who isn't in this project.` });
    earlier.add(id);
  });

  if (draft.steps.length < 2) return problems;
  const loop = findLoop(draft.edges);
  if (loop.length) {
    const path = [...loop, loop[0]].join(" → ");
    problems.push({ steps: loop, message: `The arrows go round in a loop (${path}). A workflow with a loop can't be published.` });
    return problems;
  }
  const joined = new Set(draft.edges.flat());
  const order = runOrder(draft);
  const loose = draft.steps.filter((s) => !joined.has(s.id));
  for (const s of loose) problems.push({ steps: [s.id], message: `Step ${order.indexOf(s.id) + 1} (${s.id}) isn't joined to the other steps.` });
  if (!loose.length && new Set(draft.edges.map(([, b]) => b)).size !== draft.steps.length - 1)
    problems.push({ steps: [], message: "The arrows don't join the steps into one line from the first step to the last." });
  return problems;
}
