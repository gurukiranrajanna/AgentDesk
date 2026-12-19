"""AD-51: the workflow engine on its own, with fake step executors: ordering, failure, retry and approval
pauses. No model, network or HTTP API is involved, so these run fast and pin down the engine's rules."""
import pytest
from sqlalchemy import select

from app.models import Project, WorkflowRun, WorkflowStepRun
from app.workflows.definition import Definition
from app.workflows.engine import MAX_OUTPUT, Engine, NotRetryable, Pause, StepCall, StepError
from tests.workspace_helpers import workspace_id


class Script:
    """A fake executor: answers each call with the next scripted item (text, an exception, or a function)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list[StepCall] = []

    def __call__(self, call: StepCall) -> str:
        self.calls.append(call)
        answer = self.answers.pop(0) if self.answers else f"out:{call.step.id}"
        if isinstance(answer, BaseException):
            raise answer
        return answer(call) if callable(answer) else answer

    @property
    def texts(self) -> list[str]:
        return [c.text for c in self.calls]


@pytest.fixture
def project(session):
    p = Project(workspace_id=workspace_id(session), name="Blog")
    session.add(p)
    session.commit()
    return p


def agent(step_id, prompt="go", **extra):
    return {"id": step_id, "type": "agent", "agent": "writer", "prompt": prompt, **extra}


def approval(step_id, message="ok?"):
    return {"id": step_id, "type": "approval", "message": message}


def start(session, project, steps, *, agent_exec=None, approval_exec=None, inputs=None, spec_inputs=()):
    executors = {}
    if agent_exec is not None:
        executors["agent"] = agent_exec
    if approval_exec is not None:
        executors["approval"] = approval_exec
    engine = Engine(session, executors)
    definition = Definition.model_validate({"inputs": list(spec_inputs), "steps": steps})
    return engine, engine.start(project, definition, inputs or {}, name="flow")


def attempts(session, run) -> list[tuple[str, str, int]]:
    rows = session.scalars(select(WorkflowStepRun).where(WorkflowStepRun.run_id == run.id).order_by(WorkflowStepRun.id))
    return [(r.step_id, r.status, r.attempt) for r in rows]


# Ordering


def test_steps_run_in_the_order_they_are_written(session, project):
    script = Script()
    _, run = start(session, project, [agent("c"), agent("a"), agent("b")], agent_exec=script)
    assert [c.step.id for c in script.calls] == ["c", "a", "b"]
    assert [c.record.position for c in script.calls] == [0, 1, 2]
    assert run.status == "done" and run.output == "out:b"


def test_previous_is_empty_for_the_first_step_and_the_last_output_after(session, project):
    script = Script("one", "two", "three")
    steps = [agent("a", "[{{previous}}]"), agent("b", "[{{previous}}]"), agent("c", "[{{previous}}]")]
    start(session, project, steps, agent_exec=script)
    assert script.texts == ["[]", "[one]", "[two]"]


def test_any_earlier_step_can_be_named(session, project):
    script = Script("one", "two", "three")
    steps = [agent("a"), agent("b"), agent("c", "{{steps.a}}+{{steps.b}}+{{ previous }}")]
    start(session, project, steps, agent_exec=script)
    assert script.texts[-1] == "one+two+two"


def test_inputs_are_filled_in(session, project):
    script = Script()
    spec = [{"name": "topic", "description": "", "required": True}]
    start(session, project, [agent("a", "about {{inputs.topic}}")], agent_exec=script, inputs={"topic": "tea"},
          spec_inputs=spec)
    assert script.texts == ["about tea"]


def test_an_empty_workflow_is_done_at_once(session, project):
    _, run = start(session, project, [])
    assert run.status == "done" and run.output == "" and run.finished_at is not None


def test_the_longest_workflow_runs_every_step(session, project):
    script = Script()
    _, run = start(session, project, [agent(f"s{i}") for i in range(20)], agent_exec=script)
    assert run.status == "done" and len(script.calls) == 20


def test_a_huge_output_is_cut(session, project):
    script = Script("x" * (MAX_OUTPUT + 10), lambda call: str(len(call.text)))
    _, run = start(session, project, [agent("a"), agent("b", "{{previous}}")], agent_exec=script)
    assert run.output == str(MAX_OUTPUT)


def test_each_step_call_carries_its_run_and_record(session, project):
    seen = []
    script = Script(lambda call: seen.append((call.record.status, call.record.attempt, call.record.input)) or "x")
    _, run = start(session, project, [agent("a")], agent_exec=script)
    (call,) = script.calls
    assert call.run.id == run.id and call.project.id == project.id
    assert seen == [("running", 1, "go")]


# Failure


def test_a_failure_stops_the_run_where_it_happened(session, project):
    script = Script("one", StepError("bad gateway"))
    _, run = start(session, project, [agent("a"), agent("b"), agent("c")], agent_exec=script)
    assert run.status == "failed" and run.error == "Step 2 (b) failed: bad gateway"
    assert run.output == "" and run.finished_at is not None
    assert attempts(session, run) == [("a", "done", 1), ("b", "failed", 1)]


def test_a_step_type_without_an_executor_fails(session, project):
    _, run = start(session, project, [approval("check")])
    assert run.error == "Step 1 (check) failed: approval steps can't run here yet."


def test_an_unexpected_error_is_kept_out_of_the_run(session, project):
    _, run = start(session, project, [agent("a")], agent_exec=Script(KeyError("api_key=abc123")))
    assert run.error == "Step 1 (a) failed: something unexpected went wrong."
    assert "abc123" not in "".join(r.error for r in session.scalars(select(WorkflowStepRun)))


# Retry


def test_a_failed_run_retries_from_the_failed_step(session, project):
    script = Script("one", StepError("busy"), "two", "three")
    engine, run = start(session, project, [agent("a"), agent("b", "{{previous}}"), agent("c", "{{steps.b}}")],
                        agent_exec=script)
    run = engine.retry(run)
    assert run.status == "done" and run.error == "" and run.output == "three"
    assert attempts(session, run) == [("a", "done", 1), ("b", "failed", 1), ("b", "done", 2), ("c", "done", 1)]
    assert script.texts == ["go", "one", "one", "two"]  # a ran once; c used b's successful attempt


def test_only_a_failed_run_can_be_retried(session, project):
    engine, done = start(session, project, [agent("a")], agent_exec=Script())
    with pytest.raises(NotRetryable):
        engine.retry(done)
    engine, waiting = start(session, project, [approval("check")], approval_exec=Script(Pause()))
    with pytest.raises(NotRetryable):
        engine.retry(waiting)


def test_a_retry_is_claimed_once(session, project):
    engine, run = start(session, project, [agent("a")], agent_exec=Script(StepError("busy")))
    engine.claim_retry(run)
    with pytest.raises(NotRetryable):
        engine.claim_retry(run)
    assert session.get(WorkflowRun, run.id).status == "running"


def test_a_retry_clears_the_old_error_and_end_time(session, project):
    engine, run = start(session, project, [agent("a")], agent_exec=Script(StepError("busy")))
    engine.claim_retry(run)
    assert (run.status, run.error, run.finished_at) == ("running", "", None)


def test_step_retries_try_again_at_once(session, project):
    script = Script(StepError("busy"), StepError("busy"), "ok")
    _, run = start(session, project, [agent("a", retries=2)], agent_exec=script)
    assert run.status == "done"
    assert attempts(session, run) == [("a", "failed", 1), ("a", "failed", 2), ("a", "done", 3)]


def test_a_step_without_retries_fails_on_the_first_error(session, project):
    script = Script(StepError("busy"), "never")
    _, run = start(session, project, [agent("a")], agent_exec=script)
    assert run.status == "failed" and len(script.calls) == 1


def test_errors_marked_not_retryable_skip_step_retries(session, project):
    script = Script(StepError("no such agent", retryable=False), "never")
    _, run = start(session, project, [agent("a", retries=3)], agent_exec=script)
    assert run.status == "failed" and len(script.calls) == 1


def test_a_manual_retry_gets_the_steps_retries_again(session, project):
    script = Script(StepError("busy"), StepError("busy"), StepError("busy"), "ok")
    engine, run = start(session, project, [agent("a", retries=1)], agent_exec=script)
    assert run.status == "failed"
    run = engine.retry(run)
    assert run.status == "done"
    assert [a for _, _, a in attempts(session, run)] == [1, 2, 3, 4]


# Approval pauses


def test_a_pause_stops_the_run_and_nothing_after_runs(session, project):
    after = Script()
    _, run = start(session, project, [approval("check"), agent("a")], agent_exec=after, approval_exec=Script(Pause()))
    assert run.status == "waiting" and run.finished_at is None
    assert attempts(session, run) == [("check", "waiting", 1)]
    assert after.calls == []


def test_approving_carries_on_from_the_next_step(session, project):
    after = Script()
    engine, run = start(session, project, [agent("a"), approval("check"), agent("b", "{{previous}}|{{steps.a}}")],
                        agent_exec=after, approval_exec=Script(Pause()))
    record = session.scalars(select(WorkflowStepRun).where(WorkflowStepRun.status == "waiting")).one()
    run = engine.resume(record, approved=True)
    assert run.status == "done"
    assert after.texts == ["go", "approved|out:a"]
    assert attempts(session, run) == [("a", "done", 1), ("check", "done", 1), ("b", "done", 1)]


def test_rejecting_fails_the_run_at_the_approval(session, project):
    after = Script()
    engine, run = start(session, project, [approval("check"), agent("a")], agent_exec=after, approval_exec=Script(Pause()))
    record = session.scalars(select(WorkflowStepRun).where(WorkflowStepRun.status == "waiting")).one()
    run = engine.resume(record, approved=False)
    assert run.status == "failed" and run.error == "Step 1 (check) failed: you rejected it, so the run stopped."
    assert after.calls == []


def test_a_decision_only_counts_once(session, project):
    after = Script()
    engine, run = start(session, project, [approval("check"), agent("a")], agent_exec=after, approval_exec=Script(Pause()))
    record = session.scalars(select(WorkflowStepRun).where(WorkflowStepRun.status == "waiting")).one()
    engine.resume(record, approved=True)
    run = engine.resume(record, approved=False)  # too late: the step isn't waiting any more
    assert run.status == "done" and len(after.calls) == 1


def test_several_pauses_in_one_run(session, project):
    engine, run = start(session, project, [approval("one"), approval("two"), agent("a")],
                        agent_exec=Script(), approval_exec=Script(Pause(), Pause()))
    for expected in ("waiting", "done"):
        record = session.scalars(
            select(WorkflowStepRun).where(WorkflowStepRun.run_id == run.id, WorkflowStepRun.status == "waiting")
        ).one()
        run = engine.resume(record, approved=True)
        assert run.status == expected
