import type { WorkflowStep } from "@/lib/types";
import { checkDraft, findLoop } from "./checks";
import type { Draft } from "./draft";

const approval = (id: string, message = "ok?"): WorkflowStep => ({ id, type: "approval", message });
const draft = (steps: WorkflowStep[], edges: [string, string][], inputs: Draft["inputs"] = []): Draft => ({ inputs, steps, edges, positions: {} });

describe("builder checks (AD-56)", () => {
  it("finds nothing wrong with steps joined in one line", () => {
    expect(checkDraft(draft([approval("a"), approval("b", "{{steps.a}}")], [["a", "b"]]))).toEqual([]);
    expect(checkDraft(draft([approval("a")], []))).toEqual([]);
  });

  it("finds a loop and names its steps", () => {
    expect(findLoop([["a", "b"], ["b", "c"], ["c", "b"]])).toEqual(["b", "c"]);
    const problems = checkDraft(draft([approval("a"), approval("b")], [["a", "b"], ["b", "a"]]));
    expect(problems).toEqual([
      { steps: ["a", "b"], message: "The arrows go round in a loop (a → b → a). A workflow with a loop can't be published." },
    ]);
  });

  it("flags steps left out of the line, and separate lines", () => {
    expect(checkDraft(draft([approval("a"), approval("b"), approval("c")], [["a", "b"]]))).toEqual([
      { steps: ["c"], message: "Step 3 (c) isn't joined to the other steps." },
    ]);
    const two = checkDraft(draft([approval("a"), approval("b"), approval("c"), approval("d")], [["a", "b"], ["c", "d"]]));
    expect(two.map((p) => p.message)).toEqual(["The arrows don't join the steps into one line from the first step to the last."]);
  });

  it("flags inputs that don't exist, later steps and agents that aren't in the project", () => {
    const steps: WorkflowStep[] = [
      { id: "write", type: "agent", agent: "ghost", prompt: "About {{ inputs.topic }} and {{inputs.tone}} after {{steps.post}}" },
      { id: "post", type: "webhook", url: "https://x.example", body: "{{steps.post}}" },
    ];
    const problems = checkDraft(draft(steps, [["write", "post"]], [{ name: "topic", description: "", required: true }]), ["writer"]);
    expect(problems.map((p) => p.message)).toEqual([
      "Step 1 (write) uses {{inputs.tone}}, but there's no input called tone.",
      "Step 1 (write) uses {{steps.post}}, but only earlier steps can be used.",
      "Step 1 (write) asks @ghost, who isn't in this project.",
      "Step 2 (post) can't use its own output.",
    ]);
    expect(checkDraft(draft(steps.slice(0, 1), []), undefined).some((p) => p.message.includes("@ghost"))).toBe(false);
  });
});
