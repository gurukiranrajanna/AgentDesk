"""AD-47: a workflow is ordered steps with inputs and outputs, and it round-trips through save and load."""
import pytest
from pydantic import ValidationError

from app.models import Project, Workflow
from app.workflows import definition as wd
from tests.workspace_helpers import workspace_id

EXAMPLE = {
    "inputs": [{"name": "topic", "description": "What to write about", "required": True}],
    "steps": [
        {"id": "research", "name": "Research", "type": "agent", "agent": "researcher",
         "prompt": "Find facts about {{inputs.topic}}.", "retries": 1},
        {"id": "approve", "name": "", "type": "approval", "message": "Publish this?\n\n{{steps.research}}"},
        {"id": "post", "name": "Post it", "type": "webhook", "url": "https://hooks.example.com/post", "body": "{{previous}}", "retries": 0},
    ],
}


def test_a_workflow_round_trips_through_save_and_load_unchanged(session):
    project = Project(workspace_id=workspace_id(session), name="Blog")
    session.add(project)
    session.flush()
    original = wd.Definition.model_validate(EXAMPLE)
    session.add(Workflow(project_id=project.id, name="write-post", definition=wd.dump(original)))
    session.commit()
    session.expire_all()

    saved = session.query(Workflow).one()
    loaded = wd.load(saved.definition)
    assert loaded == original
    assert loaded.model_dump(exclude_none=True) == EXAMPLE
    assert wd.dump(loaded) == saved.definition
    assert [type(s).__name__ for s in loaded.steps] == ["AgentStep", "ApprovalStep", "WebhookStep"]
    assert saved.handle == "@flow:write-post"


def test_a_new_workflow_starts_empty(session):
    project = Project(workspace_id=workspace_id(session), name="Blog")
    session.add(project)
    session.flush()
    session.add(Workflow(project_id=project.id, name="draft"))
    session.commit()
    assert wd.load(session.query(Workflow).one().definition) == wd.Definition()


def test_steps_keep_their_order():
    steps = [{"id": f"s{n}", "type": "approval", "message": "ok?"} for n in range(5, 0, -1)]
    assert [s.id for s in wd.Definition.model_validate({"steps": steps}).steps] == ["s5", "s4", "s3", "s2", "s1"]


def _error(data) -> str:
    with pytest.raises(ValidationError) as caught:
        wd.Definition.model_validate(data)
    return str(caught.value)


@pytest.mark.parametrize(
    ("steps", "inputs", "message"),
    [
        ([{"id": "a", "type": "approval", "message": "{{inputs.nope}}"}], [], "there's no input called nope"),
        ([{"id": "a", "type": "approval", "message": "{{steps.b}}"}, {"id": "b", "type": "approval", "message": "x"}], [],
         "only earlier steps can be used"),
        ([{"id": "a", "type": "approval", "message": "{{steps.a}}"}], [], "can't use its own output"),
        ([{"id": "a", "type": "approval", "message": "x"}, {"id": "a", "type": "approval", "message": "y"}], [],
         "Each step needs its own id"),
        ([], [{"name": "x"}, {"name": "x"}], "Each input needs its own name"),
    ],
)
def test_bad_references_and_duplicates_are_refused(steps, inputs, message):
    assert message in _error({"inputs": inputs, "steps": steps})


@pytest.mark.parametrize(
    "step",
    [
        {"id": "a", "type": "email", "message": "x"},
        {"id": "Bad-Id", "type": "approval", "message": "x"},
        {"id": "a", "type": "agent", "agent": "pm", "prompt": ""},
        {"id": "a", "type": "agent", "agent": "pm", "prompt": "x", "model": "big"},
        {"id": "a", "type": "webhook", "url": "x"},
    ],
)
def test_malformed_steps_are_refused(step):
    with pytest.raises(ValidationError):
        wd.Definition.model_validate({"steps": [step]})


def test_at_most_twenty_steps():
    steps = [{"id": f"s{n}", "type": "approval", "message": "ok?"} for n in range(wd.MAX_STEPS + 1)]
    with pytest.raises(ValidationError):
        wd.Definition.model_validate({"steps": steps})


def test_render_fills_inputs_earlier_outputs_and_previous():
    text = "{{ inputs.topic }} / {{steps.research}} / {{previous}} / {{inputs.missing}}"
    assert wd.render(text, {"topic": "tea"}, {"research": "facts"}, "last") == "tea / facts / last / "


def test_render_leaves_other_braces_alone():
    assert wd.render("{{name}} and {not a ref}", {}, {}, "") == "{{name}} and {not a ref}"


# AD-52: the builder's layout


def _with_layout(layout):
    return {**EXAMPLE, "layout": layout}


def test_a_layout_saves_where_steps_are_drawn_and_the_arrows_between_them():
    ids = [s["id"] for s in EXAMPLE["steps"]]
    layout = {"positions": {ids[0]: {"x": 40, "y": 80}}, "edges": [[ids[0], ids[1]], [ids[1], ids[2]]]}
    definition = wd.Definition.model_validate(_with_layout(layout))
    assert wd.load(wd.dump(definition)) == definition
    assert definition.layout.edges == [(ids[0], ids[1]), (ids[1], ids[2])]


def test_a_definition_without_a_layout_saves_no_layout():
    assert "layout" not in wd.dump(wd.Definition.model_validate(EXAMPLE))


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ({"positions": {"ghost": {"x": 0, "y": 0}}}, "places a step called ghost"),
        ({"edges": [["ghost", "approve"]]}, "joins a step called ghost"),
        ({"edges": [["research", "research"]]}, "back to itself"),
        ({"edges": [["research", "approve"], ["research", "approve"]]}, "two arrows from research to approve"),
        ({"positions": {"research": {"x": -1, "y": 0}}}, "greater than or equal to 0"),
    ],
)
def test_a_layout_must_match_the_steps(layout, message):
    with pytest.raises(ValidationError, match=message):
        wd.Definition.model_validate(_with_layout(layout))


# AD-56: publishing checks the arrows


def _problems(*edges):
    return wd.layout_problems(wd.Definition.model_validate(_with_layout({"edges": [list(e) for e in edges]})))


def test_arrows_in_step_order_have_no_problems():
    a, b, c = (s["id"] for s in EXAMPLE["steps"])
    assert _problems((b, c), (a, b)) == []
    assert wd.layout_problems(wd.Definition.model_validate(EXAMPLE)) == []


def test_a_loop_is_named_step_by_step():
    a, b, c = (s["id"] for s in EXAMPLE["steps"])
    [(index, message)] = _problems((a, b), (b, c), (c, b))
    assert index is None and f"({b} → {c} → {b})" in message


def test_loose_steps_are_flagged_by_position():
    a, b, c = (s["id"] for s in EXAMPLE["steps"])
    assert _problems((a, b)) == [(2, f"Step 3 ({c}) isn't joined to the other steps.")]
    assert [i for i, _ in _problems()] == [0, 1, 2]


def test_arrows_that_skip_or_reverse_steps_are_flagged():
    a, b, c = (s["id"] for s in EXAMPLE["steps"])
    [(index, message)] = _problems((a, c), (c, b))
    assert index is None and "one line" in message
