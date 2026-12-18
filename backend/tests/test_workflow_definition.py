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
    assert loaded.model_dump() == EXAMPLE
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
