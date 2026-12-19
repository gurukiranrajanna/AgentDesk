import type { WorkflowStep } from "@/lib/types";
import { fromDefinition, idProblem, reduceDraft, runOrder, toDefinition, type Draft } from "./draft";

const step = (id: string): WorkflowStep => ({ id, type: "approval", message: "ok?" });
const empty: Draft = { inputs: [], steps: [], positions: {}, edges: [] };

function build(...types: ("agent" | "webhook" | "approval")[]): Draft {
  return types.reduce((d, t) => reduceDraft(d, { type: "add", stepType: t, agent: "writer" }), empty);
}

describe("workflow draft (AD-52)", () => {
  it("joins each new step to the end of the chain, to the right of it", () => {
    const d = build("agent", "webhook", "approval");
    expect(d.steps.map((s) => s.id)).toEqual(["agent_1", "webhook_1", "approval_1"]);
    expect(d.edges).toEqual([["agent_1", "webhook_1"], ["webhook_1", "approval_1"]]);
    expect(d.positions.webhook_1.x).toBeGreaterThan(d.positions.agent_1.x);
    expect(d.steps[0]).toMatchObject({ type: "agent", agent: "writer" });
  });

  it("orders steps by the arrows, not by when they were added", () => {
    let d = build("agent", "webhook", "approval");
    d = reduceDraft(d, { type: "disconnect", from: "agent_1", to: "webhook_1" });
    d = reduceDraft(d, { type: "disconnect", from: "webhook_1", to: "approval_1" });
    d = reduceDraft(d, { type: "connect", from: "approval_1", to: "agent_1" });
    d = reduceDraft(d, { type: "connect", from: "agent_1", to: "webhook_1" });
    expect(runOrder(d)).toEqual(["approval_1", "agent_1", "webhook_1"]);
    expect(toDefinition(d).steps.map((s) => s.id)).toEqual(["approval_1", "agent_1", "webhook_1"]);
    expect(toDefinition(d).layout?.edges).toEqual(d.edges);
  });

  it("gives each step one arrow out and one in, so a new arrow replaces the old", () => {
    let d = build("agent", "webhook", "approval");
    d = reduceDraft(d, { type: "connect", from: "agent_1", to: "approval_1" });
    expect(d.edges).toEqual([["agent_1", "approval_1"]]);
    expect(reduceDraft(d, { type: "connect", from: "agent_1", to: "agent_1" })).toBe(d);
  });

  it("joins the steps either side when one is deleted from the middle", () => {
    const d = reduceDraft(build("agent", "webhook", "approval"), { type: "remove", id: "webhook_1" });
    expect(d.steps.map((s) => s.id)).toEqual(["agent_1", "approval_1"]);
    expect(d.edges).toEqual([["agent_1", "approval_1"]]);
    expect(d.positions).not.toHaveProperty("webhook_1");
  });

  it("puts steps the arrows don't reach last, and keeps a loop from hanging", () => {
    const loop: Draft = { ...empty, steps: [step("a"), step("b"), step("c")], edges: [["a", "b"], ["b", "a"]] };
    expect(runOrder(loop)).toEqual(["c", "a", "b"]);
  });

  it("lays out a workflow made without the builder in a row, joined in order", () => {
    const d = fromDefinition({ inputs: [], steps: [step("a"), step("b")] });
    expect(d.edges).toEqual([["a", "b"]]);
    expect(d.positions.b.x).toBeGreaterThan(d.positions.a.x);
  });

  it("keeps positions within the canvas", () => {
    const d = reduceDraft(build("agent"), { type: "move", id: "agent_1", x: -30, y: 12 });
    expect(d.positions.agent_1).toEqual({ x: 0, y: 12 });
  });
});

describe("editing steps (AD-53)", () => {
  const chain = (): Draft =>
    fromDefinition({
      inputs: [],
      steps: [
        { id: "write", type: "agent", agent: "writer", prompt: "Hi" },
        { id: "check", type: "approval", message: "Ok? {{steps.write}} and {{steps.writer}}" },
        { id: "post", type: "webhook", url: "https://x.example", body: "{{ steps.write }}" },
      ],
    });

  it("changes one step's settings", () => {
    const d = reduceDraft(chain(), { type: "update", id: "write", patch: { agent: "editor", retries: 2 } });
    expect(d.steps[0]).toMatchObject({ id: "write", agent: "editor", retries: 2 });
  });

  it("renames a step everywhere it is used, and nowhere else", () => {
    const d = reduceDraft(chain(), { type: "rename", id: "write", to: "draft" });
    expect(d.steps.map((s) => s.id)).toEqual(["draft", "check", "post"]);
    expect(d.steps[1]).toMatchObject({ message: "Ok? {{steps.draft}} and {{steps.writer}}" });
    expect(d.steps[2]).toMatchObject({ body: "{{steps.draft}}" });
    expect(d.edges).toEqual([["draft", "check"], ["check", "post"]]);
    expect(d.positions.draft).toBeDefined();
    expect(d.positions.write).toBeUndefined();
  });

  it("refuses a step id that is taken or badly formed", () => {
    const d = chain();
    expect(idProblem(d, "write", "check")).toBe("Another step is called check.");
    expect(idProblem(d, "write", "Write")).toMatch(/Start with a letter/);
    expect(idProblem(d, "write", "write")).toBe("");
    expect(reduceDraft(d, { type: "rename", id: "write", to: "check" })).toBe(d);
  });

  it("replaces the workflow's inputs", () => {
    const d = reduceDraft(chain(), { type: "inputs", inputs: [{ name: "topic", description: "", required: true }] });
    expect(toDefinition(d).inputs).toEqual([{ name: "topic", description: "", required: true }]);
  });
});
