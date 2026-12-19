"""Run a workflow: its steps in order, each step's output passed on to the ones after it (AD-48).

The engine knows the order and the bookkeeping; what a step does is up to its executor, one per step type.
An executor gets the step with its text already filled in and returns the step's output, or raises:

- ``StepError`` when the step failed, with a message that is safe to show the owner
- ``Pause`` when the step has to wait for the owner (approval steps, AD-49)

Every attempt at a step leaves a row, so a run's history shows what each step was given and gave back.
A failing agent or webhook step is tried again up to its ``retries``, and a failed run can be retried
later from the step that failed, without running the steps before it again (AD-50).
"""
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import untrusted
from app.models import Project, WorkflowRun, WorkflowStepRun, utcnow
from app.workflows.definition import MAX_TEXT, Definition, dump, load, render

log = logging.getLogger(__name__)

MAX_OUTPUT = 50_000  # characters kept from one step's output


class StepError(Exception):
    """A step failed. The message is shown to the owner, so it never holds a secret.

    retryable is False when trying again at once can't help, such as a missing agent or key (AD-50).
    """

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


class NotRetryable(Exception):
    """Only a failed run can be retried."""


class Pause(Exception):
    """The step waits for the owner; the run carries on when it's resumed (AD-49)."""


class InputError(ValueError):
    """The inputs given don't fit the workflow's declared inputs."""


@dataclass
class StepCall:
    """What an executor is given for one attempt at one step."""

    db: Session
    project: Project
    run: WorkflowRun
    record: WorkflowStepRun
    step: object  # AgentStep | WebhookStep | ApprovalStep
    text: str  # the step's text with every reference filled in


Executor = Callable[[StepCall], str]


def check_inputs(definition: Definition, given: dict) -> dict[str, str]:
    """The values to run with: every required input present, nothing undeclared, all text."""
    declared = {i.name: i for i in definition.inputs}
    unknown = sorted(set(given) - set(declared))
    if unknown:
        raise InputError(f"This workflow has no input called {', '.join(unknown)}.")
    values: dict[str, str] = {}
    for name, spec in declared.items():
        value = given.get(name, "")
        if not isinstance(value, str):
            raise InputError(f"The input {name} must be text.")
        value = value.strip()
        if len(value) > MAX_TEXT:
            raise InputError(f"The input {name} is longer than {MAX_TEXT} characters.")
        if spec.required and not value:
            raise InputError(f"The input {name} is required.")
        values[name] = value
    return values


def step_text(step) -> str:
    texts = step.texts()
    return texts[0] if texts else ""


@dataclass
class Engine:
    db: Session
    executors: dict[str, Executor] = field(default_factory=dict)

    def start(
        self,
        project: Project,
        definition: Definition,
        inputs: dict,
        *,
        name: str,
        workflow_id: int | None = None,
        message_id: int | None = None,
        user_id: int | None = None,
        test: bool = False,
    ) -> WorkflowRun:
        """Record a new run and carry it as far as it goes. Raises InputError before recording anything."""
        values = check_inputs(definition, inputs)
        run = WorkflowRun(
            project_id=project.id, workflow_id=workflow_id, workflow_name=name, definition=dump(definition),
            inputs=json.dumps(values), status="running", test=test, message_id=message_id,
            started_by_user_id=user_id,
        )
        self.db.add(run)
        self.db.commit()
        return self.advance(run)

    def advance(self, run: WorkflowRun) -> WorkflowRun:
        """Run the steps after the last finished one until the run is done, fails or has to wait."""
        definition = load(run.definition)
        inputs = json.loads(run.inputs or "{}")
        project = self.db.get(Project, run.project_id)
        outputs = self.outputs(run)
        start = len(outputs)  # steps run in order, so the finished ones are the first ones
        previous = outputs[definition.steps[start - 1].id] if start else ""
        kinds = {step.id: step.type for step in definition.steps}
        run.status = "running"
        self.db.commit()

        for position in range(start, len(definition.steps)):
            step = definition.steps[position]
            text = self._render(step, position, definition, kinds, inputs, outputs, previous)
            tries = 0
            while True:
                tries += 1
                record = WorkflowStepRun(
                    run_id=run.id, position=position, step_id=step.id, step_type=step.type,
                    attempt=self._attempts(run, position) + 1, status="running", input=text, started_at=utcnow(),
                )
                self.db.add(record)
                self.db.commit()
                try:
                    output = self._execute(StepCall(self.db, project, run, record, step, record.input))
                    break
                except Pause:
                    record.status = "waiting"
                    run.status = "waiting"
                    self.db.commit()
                    return run
                except StepError as exc:
                    if exc.retryable and tries <= getattr(step, "retries", 0):
                        self._fail_attempt(record, exc.message)  # AD-50: try again at once
                        continue
                    return self._fail(run, record, position, step.id, exc.message)
            record.output = output[:MAX_OUTPUT]
            record.status = "done"
            record.finished_at = utcnow()
            self.db.commit()
            outputs[step.id] = record.output
            previous = record.output

        run.status = "done"
        run.output = previous
        run.finished_at = utcnow()
        self.db.commit()
        return run

    def retry(self, run: WorkflowRun) -> WorkflowRun:
        """AD-50: try a failed run again from the step that failed. Earlier steps keep their outputs and
        don't run again. Raises NotRetryable unless the run has failed (so two retries can't both start)."""
        self.claim_retry(run)
        return self.advance(run)

    def claim_retry(self, run: WorkflowRun) -> None:
        """Move a failed run back to running, once. Raises NotRetryable if it isn't failed (any more)."""
        result = self.db.execute(
            update(WorkflowRun)
            .where(WorkflowRun.id == run.id, WorkflowRun.status == "failed")
            .values(status="running", error="", finished_at=None)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            self.db.rollback()
            raise NotRetryable(f"Workflow run {run.id} hasn't failed, so there's nothing to retry.")
        self.db.commit()
        self.db.refresh(run)

    def resume(self, record: WorkflowStepRun, approved: bool) -> WorkflowRun:
        """AD-49: the owner decided on the approval a waiting step asked for. Approved carries the run on
        from the next step; rejected stops it there."""
        run = self.db.get(WorkflowRun, record.run_id)
        if record.status != "waiting" or run.status != "waiting":
            return run
        if not approved:
            return self._fail(run, record, record.position, record.step_id, "you rejected it, so the run stopped.")
        record.status = "done"
        record.output = "approved"
        record.finished_at = utcnow()
        self.db.commit()
        return self.advance(run)

    @staticmethod
    def _render(step, position, definition, kinds, inputs, outputs, previous) -> str:
        """Fill in a step's text. An agent sees a webhook step's output only as untrusted data (AD-76),
        since it comes from outside AgentDesk."""
        if step.type != "agent":
            return render(step_text(step), inputs, outputs, previous)
        shown = {
            sid: untrusted.wrap(f"workflow step {sid}", out) if kinds.get(sid) == "webhook" else out
            for sid, out in outputs.items()
        }
        before = definition.steps[position - 1] if position else None
        if before is not None and before.type == "webhook":
            previous = untrusted.wrap(f"workflow step {before.id}", previous)
        return render(step_text(step), inputs, shown, previous)

    def outputs(self, run: WorkflowRun) -> dict[str, str]:
        """Each finished step's output by step id, from its latest successful attempt."""
        rows = self.db.execute(
            select(WorkflowStepRun.step_id, WorkflowStepRun.output)
            .where(WorkflowStepRun.run_id == run.id, WorkflowStepRun.status == "done")
            .order_by(WorkflowStepRun.position, WorkflowStepRun.id)
        ).all()
        return {step_id: output for step_id, output in rows}

    def _attempts(self, run: WorkflowRun, position: int) -> int:
        return len(self.db.scalars(
            select(WorkflowStepRun.id).where(WorkflowStepRun.run_id == run.id, WorkflowStepRun.position == position)
        ).all())

    def _execute(self, call: StepCall) -> str:
        executor = self.executors.get(call.step.type)
        if executor is None:
            raise StepError(f"{call.step.type} steps can't run here yet.")
        try:
            return executor(call)
        except (StepError, Pause):
            raise
        except Exception:
            log.exception("workflow step %s of run %s failed", call.step.id, call.run.id)
            self.db.rollback()
            raise StepError("something unexpected went wrong.") from None

    def _fail_attempt(self, record: WorkflowStepRun, error: str) -> None:
        record.status = "failed"
        record.error = error
        record.finished_at = utcnow()
        self.db.commit()

    def _fail(self, run: WorkflowRun, record: WorkflowStepRun, position: int, step_id: str, error: str) -> WorkflowRun:
        now = utcnow()
        record.status = "failed"
        record.error = error
        record.finished_at = now
        run.status = "failed"
        run.error = f"Step {position + 1} ({step_id}) failed: {error}"
        run.finished_at = now
        self.db.commit()
        return run
