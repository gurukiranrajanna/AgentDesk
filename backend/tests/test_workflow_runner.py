"""AD-48: a workflow runs its steps in order, passing each step's output on to the next."""
import json

import pytest
from sqlalchemy import select

from app.models import Project, UsageRecord, WorkflowRun, WorkflowStepRun
from app.runners import RunnerError
from app.workflows.definition import Definition
from app.workflows.engine import Engine, InputError, Pause, StepError
from app.workflows.steps import executors
from tests.chat_helpers import KEY, post

THREE_STEPS = {
    "inputs": [{"name": "topic", "description": "What to write about", "required": True}],
    "steps": [
        {"id": "research", "type": "agent", "agent": "researcher", "prompt": "Find three facts about {{inputs.topic}}."},
        {"id": "outline", "type": "agent", "agent": "writer", "prompt": "Outline a post from these facts:\n{{previous}}"},
        {"id": "draft", "type": "agent", "agent": "writer",
         "prompt": "Write the post on {{inputs.topic}}.\nFacts: {{steps.research}}\nOutline: {{steps.outline}}"},
    ],
}


@pytest.fixture
def project_id(owner_client):
    pid = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    for name, handle in (("Researcher", "researcher"), ("Writer", "writer")):
        r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": name, "handle": handle, "colour": "#224466"})
        assert r.status_code == 201, r.text
    owner_client.post("/api/keys", json={"api_key": KEY})
    return pid


@pytest.fixture
def db(app):
    with app.state.db.SessionLocal() as s:
        yield s


def engine(app, db, **extra) -> Engine:
    state = app.state
    found = executors(state.runner_factory, state.cipher, state.settings)
    found.update(extra)
    return Engine(db, found)


def start(app, db, project_id, spec=THREE_STEPS, inputs=None, **extra) -> WorkflowRun:
    project = db.get(Project, project_id)
    definition = Definition.model_validate(spec)
    given = {"topic": "tea"} if inputs is None else inputs
    return engine(app, db, **extra).start(project, definition, given, name="write-post")


def steps(db, run) -> list[WorkflowStepRun]:
    return list(db.scalars(select(WorkflowStepRun).where(WorkflowStepRun.run_id == run.id).order_by(WorkflowStepRun.id)))


def test_a_three_step_workflow_runs_end_to_end(app, db, project_id, stub):
    stub.script("Facts: green, black, oolong.", "1. Green 2. Black 3. Oolong", "Tea comes in three kinds...")
    run = start(app, db, project_id)

    assert run.status == "done"
    assert run.output == "Tea comes in three kinds..."
    assert run.finished_at is not None
    research, outline, draft = steps(db, run)
    assert [s.status for s in (research, outline, draft)] == ["done", "done", "done"]
    assert [s.position for s in (research, outline, draft)] == [0, 1, 2]
    assert research.input == "Find three facts about tea."
    assert outline.input == "Outline a post from these facts:\nFacts: green, black, oolong."
    assert draft.input == (
        "Write the post on tea.\nFacts: Facts: green, black, oolong.\nOutline: 1. Green 2. Black 3. Oolong"
    )
    # Each agent got exactly its step's text as the request.
    assert [r.turns[-1].content for r in stub.requests] == [research.input, outline.input, draft.input]
    assert [len(r.turns) for r in stub.requests] == [1, 1, 1]


def test_each_step_is_answered_by_the_agent_it_names(app, db, project_id, stub):
    stub.script("a", "b", "c")
    run = start(app, db, project_id)
    systems = [r.system for r in stub.requests]
    assert 'You are Researcher (@researcher) in the AgentDesk project "Blog".' in systems[0]
    assert all('You are Writer (@writer)' in s for s in systems[1:])
    assert all('one step of the workflow "write-post"' in s for s in systems)
    agents = {s.step_id: s.agent_id for s in steps(db, run)}
    assert agents["outline"] == agents["draft"] != agents["research"]


def test_steps_dont_see_the_project_chat(app, db, project_id, owner_client, stub):
    stub.script("noted")
    post(owner_client, project_id, "@writer our launch code is PINE-2211")
    stub.script("a", "b", "c")
    start(app, db, project_id)
    for request in stub.requests[1:]:
        assert "PINE-2211" not in request.system + "".join(t.content for t in request.turns)


def test_a_failed_step_stops_the_run_and_later_steps_dont_run(app, db, project_id, stub):
    stub.script("facts", RunnerError("overloaded", "The provider is busy. Try again in a minute."))
    run = start(app, db, project_id)

    assert run.status == "failed"
    assert run.error == "Step 2 (outline) failed: @writer could not reply: The provider is busy. Try again in a minute."
    research, outline = steps(db, run)  # the third step never started
    assert (research.status, outline.status) == ("done", "failed")
    assert outline.error == "@writer could not reply: The provider is busy. Try again in a minute."
    assert len(stub.requests) == 2


def test_a_step_naming_a_missing_agent_fails(app, db, project_id, stub):
    spec = {"steps": [{"id": "ask", "type": "agent", "agent": "editor", "prompt": "Check this."}]}
    run = start(app, db, project_id, spec, inputs={})
    assert run.status == "failed"
    assert run.error == "Step 1 (ask) failed: there's no @editor in this project."
    assert stub.requests == []


def test_agents_in_other_projects_arent_used(app, db, project_id, owner_client, stub):
    other = owner_client.post("/api/projects", json={"name": "Legal"}).json()["id"]
    owner_client.post(f"/api/projects/{other}/agents", json={"name": "Editor", "handle": "editor", "colour": "#224466"})
    spec = {"steps": [{"id": "ask", "type": "agent", "agent": "editor", "prompt": "Check this."}]}
    run = start(app, db, project_id, spec, inputs={})
    assert run.status == "failed" and "there's no @editor in this project" in run.error


def test_without_a_key_the_step_fails_with_a_clear_message(app, db, owner_client, stub):
    pid = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    owner_client.post(f"/api/projects/{pid}/agents", json={"name": "Researcher", "handle": "researcher", "colour": "#224466"})
    spec = {"steps": [{"id": "ask", "type": "agent", "agent": "researcher", "prompt": "Hi"}]}
    run = start(app, db, pid, spec, inputs={})
    assert run.status == "failed"
    assert "No LLM key is set" in run.error
    assert stub.requests == []


def test_agent_steps_respect_the_daily_spend_cap(app, db, project_id, owner_client, stub):
    stub.model = "claude-opus-4-1"
    stub.script(lambda request: "word " * 50_000)  # a reply big enough to spend past $1
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 1})
    run = start(app, db, project_id)
    assert run.status == "failed"
    assert run.error.startswith("Step 2 (outline) failed: Today's spend of")
    assert len(stub.requests) == 1


def test_agent_steps_record_their_usage(app, db, project_id, stub):
    stub.script("a", "b", "c")
    run = start(app, db, project_id)
    rows = steps(db, run)
    assert all(s.model == "stub" and s.tokens_in > 0 and s.tokens_out > 0 for s in rows)
    assert len(db.scalars(select(UsageRecord)).all()) == 3  # counted toward the daily cap


def test_the_key_never_reaches_a_step_output(app, db, project_id, stub):
    stub.script(f"my key is {KEY}", "b", "c")
    run = start(app, db, project_id)
    research = steps(db, run)[0]
    assert KEY not in research.output and KEY not in stub.requests[1].turns[-1].content


def test_required_inputs_are_checked_before_anything_runs(app, db, project_id, stub):
    with pytest.raises(InputError, match="The input topic is required"):
        start(app, db, project_id, inputs={})
    with pytest.raises(InputError, match="no input called tone"):
        start(app, db, project_id, inputs={"topic": "tea", "tone": "dry"})
    with pytest.raises(InputError, match="must be text"):
        start(app, db, project_id, inputs={"topic": 4})
    assert db.scalars(select(WorkflowRun)).all() == []
    assert stub.requests == []


def test_optional_inputs_default_to_empty(app, db, project_id, stub):
    spec = {
        "inputs": [{"name": "tone", "description": "", "required": False}],
        "steps": [{"id": "ask", "type": "agent", "agent": "writer", "prompt": "Write in a [{{inputs.tone}}] tone."}],
    }
    run = start(app, db, project_id, spec, inputs={})
    assert run.status == "done"
    assert json.loads(run.inputs) == {"tone": ""}
    assert steps(db, run)[0].input == "Write in a [] tone."


def test_a_run_keeps_the_definition_and_inputs_it_ran_with(app, db, project_id, stub):
    stub.script("a", "b", "c")
    run = start(app, db, project_id, inputs={"topic": "  tea  "})
    assert json.loads(run.inputs) == {"topic": "tea"}
    assert Definition.model_validate_json(run.definition) == Definition.model_validate(THREE_STEPS)
    assert run.workflow_name == "write-post" and run.test is False


def test_a_step_type_with_no_executor_fails_cleanly(app, db, project_id, stub):
    spec = {"steps": [{"id": "post", "type": "webhook", "url": "https://hooks.example.com/x", "body": "hi"}]}
    run = Engine(db, {}).start(db.get(Project, project_id), Definition.model_validate(spec), {}, name="post")
    assert run.status == "failed"
    assert run.error == "Step 1 (post) failed: webhook steps can't run here yet."


def test_an_unexpected_error_fails_the_step_without_details(app, db, project_id, stub):
    def broken(call):
        raise RuntimeError("database password is hunter2")

    run = start(app, db, project_id, agent=broken)
    assert run.status == "failed"
    assert run.error == "Step 1 (research) failed: something unexpected went wrong."
    assert "hunter2" not in steps(db, run)[0].error


def test_a_paused_run_carries_on_from_where_it_stopped(app, db, project_id, stub):
    calls = []

    def approve(call):
        calls.append(call.text)
        if len(calls) == 1:
            raise Pause()
        return "approved"

    spec = {
        "steps": [
            {"id": "first", "type": "agent", "agent": "writer", "prompt": "Draft"},
            {"id": "check", "type": "approval", "message": "Post this? {{previous}}"},
            {"id": "last", "type": "agent", "agent": "writer", "prompt": "Final: {{steps.first}} / {{previous}}"},
        ]
    }
    stub.script("draft text", "final text")
    eng = engine(app, db, approval=approve)
    run = eng.start(db.get(Project, project_id), Definition.model_validate(spec), {}, name="post")
    assert run.status == "waiting"
    assert [(s.step_id, s.status) for s in steps(db, run)] == [("first", "done"), ("check", "waiting")]

    run = eng.advance(run)
    assert run.status == "done" and run.output == "final text"
    assert [(s.step_id, s.status, s.attempt) for s in steps(db, run)] == [
        ("first", "done", 1), ("check", "waiting", 1), ("check", "done", 2), ("last", "done", 1),
    ]
    assert calls == ["Post this? draft text", "Post this? draft text"]
    assert len(stub.requests) == 2  # the first step wasn't run again
    assert stub.requests[1].turns[-1].content == "Final: draft text / approved"


def test_step_errors_raised_by_an_executor_are_shown_as_given(app, db, project_id, stub):
    def refuse(call):
        raise StepError("the address isn't on the allowed list.")

    run = start(app, db, project_id, agent=refuse)
    assert run.error == "Step 1 (research) failed: the address isn't on the allowed list."
