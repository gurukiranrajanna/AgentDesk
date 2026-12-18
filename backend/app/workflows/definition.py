"""What a workflow is: its inputs and its ordered steps (AD-47).

A definition is plain data, saved as JSON on the workflow and read back unchanged. Each step's text can
refer to the workflow's inputs and to the outputs of the steps before it:

- ``{{inputs.topic}}``: the value given for the input called topic
- ``{{steps.research}}``: what the step with id research produced
- ``{{previous}}``: what the step just before produced ("" for the first step)

Every reference is checked when the definition is read, so a saved workflow never points at an input it
doesn't have or a step that hasn't run yet.
"""
import itertools
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas import HANDLE_PATTERN, FlowInput

STEP_ID = r"^[a-z][a-z0-9_]{0,31}$"
MAX_STEPS = 20
MAX_TEXT = 8000
MAX_RETRIES = 3  # extra tries a failing agent or webhook step may have (AD-50)

# {{inputs.name}}, {{steps.id}} or {{previous}}, with optional spaces inside the braces.
REF = re.compile(r"\{\{\s*(?:(inputs|steps)\.([a-z][a-z0-9_]*)|(previous))\s*\}\}")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Step(_Strict):
    id: str = Field(pattern=STEP_ID, description="Names this step's output, as {{steps.id}}.")
    name: str = Field(default="", max_length=80, description="A label for the builder.")

    def texts(self) -> list[str]:
        """The fields that may hold references."""
        return []


class _Retryable(_Step):
    retries: int = Field(default=0, ge=0, le=MAX_RETRIES, description="Extra tries if the step fails (AD-50).")


class AgentStep(_Retryable):
    """Ask one of the project's agents; its reply is the step's output."""

    type: Literal["agent"] = "agent"
    agent: str = Field(pattern=HANDLE_PATTERN, description="The agent's handle in this project, without the @.")
    prompt: str = Field(min_length=1, max_length=MAX_TEXT)

    def texts(self) -> list[str]:
        return [self.prompt]


class WebhookStep(_Retryable):
    """POST to an allowlisted HTTPS address; the reply's text is the step's output."""

    type: Literal["webhook"] = "webhook"
    url: str = Field(min_length=8, max_length=2000)
    body: str = Field(default="", max_length=MAX_TEXT, description="Sent as the text field of the JSON body.")

    def texts(self) -> list[str]:
        return [self.body]


class ApprovalStep(_Step):
    """Stop until the owner approves; the run then carries on. Its output is "approved"."""

    type: Literal["approval"] = "approval"
    message: str = Field(min_length=1, max_length=2000, description="What the owner is asked to approve.")

    def texts(self) -> list[str]:
        return [self.message]


Step = Annotated[AgentStep | WebhookStep | ApprovalStep, Field(discriminator="type")]


class Position(_Strict):
    x: float = Field(ge=0, le=10000)
    y: float = Field(ge=0, le=10000)


class Layout(_Strict):
    """Where the builder draws each step, and the arrows between them (AD-52). The engine runs ``steps`` in
    list order; a layout only records how the canvas looks, and publishing checks the arrows match (AD-56)."""

    positions: dict[str, Position] = Field(default_factory=dict)
    edges: list[tuple[str, str]] = Field(default_factory=list, max_length=MAX_STEPS * 2)


class Definition(_Strict):
    inputs: list[FlowInput] = Field(default_factory=list, max_length=10)
    steps: list[Step] = Field(default_factory=list, max_length=MAX_STEPS)
    layout: Layout | None = None

    @model_validator(mode="after")
    def _check(self) -> "Definition":
        names = [i.name for i in self.inputs]
        if len(names) != len(set(names)):
            raise ValueError("Each input needs its own name.")
        seen: set[str] = set()
        for n, step in enumerate(self.steps, start=1):
            if step.id in seen:
                raise ValueError(f"Step {n} reuses the id {step.id}. Each step needs its own id.")
            for text in step.texts():
                for kind, name, _ in REF.findall(text):
                    if kind == "inputs" and name not in names:
                        raise ValueError(f"Step {n} ({step.id}) uses {{{{inputs.{name}}}}}, but there's no input called {name}.")
                    if kind == "steps" and name not in seen:
                        raise ValueError(
                            f"Step {n} ({step.id}) uses {{{{steps.{name}}}}}, but only earlier steps can be used."
                            if name != step.id
                            else f"Step {n} ({step.id}) can't use its own output."
                        )
            seen.add(step.id)
        if self.layout is not None:
            self._check_layout(seen)
        return self

    def _check_layout(self, ids: set[str]) -> None:
        for step_id in self.layout.positions:
            if step_id not in ids:
                raise ValueError(f"The layout places a step called {step_id}, but there's no such step.")
        pairs = set()
        for start, end in self.layout.edges:
            for end_id in (start, end):
                if end_id not in ids:
                    raise ValueError(f"An arrow joins a step called {end_id}, but there's no such step.")
            if start == end:
                raise ValueError(f"An arrow goes from {start} back to itself.")
            if (start, end) in pairs:
                raise ValueError(f"There are two arrows from {start} to {end}.")
            pairs.add((start, end))


def layout_problems(definition: Definition) -> list[tuple[int | None, str]]:
    """Why the builder's arrows don't describe what the engine will run (AD-56), as (step index or None, message).

    The engine runs ``steps`` in list order, so a drawn workflow can be published only when its arrows join every
    step into one line in that order. A workflow saved without a layout (through the API) has nothing to check.
    """
    layout = definition.layout
    steps = definition.steps
    if layout is None or len(steps) < 2:
        return []
    after: dict[str, list[str]] = {}
    for start, end in layout.edges:
        after.setdefault(start, []).append(end)
    cycle = _find_cycle(after)
    if cycle:
        loop = " → ".join([*cycle, cycle[0]])
        return [(None, f"The arrows go round in a loop ({loop}). A workflow with a loop can't be published.")]
    joined = {x for edge in layout.edges for x in edge}
    loose = [(n, f"Step {n + 1} ({s.id}) isn't joined to the other steps.") for n, s in enumerate(steps) if s.id not in joined]
    if loose:
        return loose
    chain = [(a.id, b.id) for a, b in itertools.pairwise(steps)]
    if sorted(layout.edges) != sorted(chain):
        return [(None, "The arrows don't join the steps into one line from the first step to the last.")]
    return []


def _find_cycle(after: dict[str, list[str]]) -> list[str]:
    """The steps of one loop in the arrows, in order, or an empty list."""
    state: dict[str, int] = {}  # 1 while on the current path, 2 once fully explored
    path: list[str] = []

    def visit(node: str) -> list[str]:
        state[node] = 1
        path.append(node)
        for nxt in after.get(node, []):
            if state.get(nxt) == 1:
                return path[path.index(nxt):]
            if nxt not in state and (found := visit(nxt)):
                return found
        state[node] = 2
        path.pop()
        return []

    for node in list(after):
        if node not in state and (found := visit(node)):
            return found
    return []


def load(text: str) -> Definition:
    """Read a saved definition. Raises pydantic.ValidationError if it isn't one."""
    return Definition.model_validate_json(text or "{}")


def dump(definition: Definition) -> str:
    """The JSON to save. load(dump(d)) == d."""
    return definition.model_dump_json(exclude_none=True)


def render(text: str, inputs: dict[str, str], outputs: dict[str, str], previous: str) -> str:
    """Fill in a step's references. Unknown names were refused when the definition was read."""

    def value(match: re.Match) -> str:
        kind, name, prev = match.groups()
        if prev:
            return previous
        return (inputs if kind == "inputs" else outputs).get(name, "")

    return REF.sub(value, text)
