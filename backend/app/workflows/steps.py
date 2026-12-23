"""What each kind of workflow step does (AD-48, AD-49).

An agent step asks one of the project's agents, with the step's prompt as the whole request: the agent
sees its own system prompt, the team rules and the project's memory, but not the chat. Its reply is the
step's output. The call draws on the project's key and the daily spend cap, like a chat run does.

A webhook step POSTs its body to an allowlisted HTTPS address with the flow secret, like a flow does, and
the reply's text is its output. An approval step asks the owner in chat and pauses the run until they
decide (AD-49).
"""
from dataclasses import dataclass

from sqlalchemy import select

from app import approvals, flows, memory, tenancy, untrusted
from app.chat.service import NO_KEY, daily_cap_message
from app.config import Settings
from app.crypto import KeyCipher
from app.flow_client import FlowCallError, call_webhook
from app.keys import key_for_agent, target_for_agent
from app.models import Agent, Approval, Message, WorkflowRun, WorkflowStepRun
from app.redact import redact
from app.runners import RunnerError, RunRequest, Turn
from app.runners.factory import RunnerFactory
from app.templates import TEAM_RULES
from app.usage import record_usage
from app.workflows.engine import Engine, Executor, Pause, StepCall, StepError

WORKFLOW_FRAME = (
    "You are running one step of the workflow \"{workflow}\". The message below is the whole request: "
    "answer it directly. Your reply is passed on to the workflow's next step, not posted in chat, so don't "
    "hand off to teammates."
)


@dataclass
class AgentSteps:
    runner_factory: RunnerFactory
    cipher: KeyCipher
    defaults: Settings | None = None

    def __call__(self, call: StepCall) -> str:
        db, project, step = call.db, call.project, call.step
        agent = db.scalar(select(Agent).where(Agent.project_id == project.id, Agent.handle == step.agent))
        if agent is None:
            raise StepError(f"there's no @{step.agent} in this project.", retryable=False)
        call.record.agent_id = agent.id
        over_cap = daily_cap_message(db, self.defaults)
        if over_cap is not None:
            raise StepError(over_cap, retryable=False)
        key = key_for_agent(db, project, agent)  # AD-159
        if key is None:
            raise StepError(NO_KEY, retryable=False)
        api_key = self.cipher.decrypt(key.encrypted_key)
        request = RunRequest(system=self._system(call, agent), turns=[Turn("user", call.text)])
        try:
            result = self.runner_factory(api_key, target_for_agent(key, agent)).run(request)
        except RunnerError as exc:
            if exc.usage is not None:  # a refusal is still billed
                self._charge(call, key.id, exc.model, exc.usage)
            raise StepError(f"@{agent.handle} could not reply: {exc.message}") from None
        self._charge(call, key.id, result.model, result.usage)
        return redact(result.text, [api_key])

    def _system(self, call: StepCall, agent: Agent) -> str:
        frame = f"You are {agent.name} (@{agent.handle}) in the AgentDesk project \"{call.project.name}\"."
        parts = [frame, agent.system_prompt.strip(), WORKFLOW_FRAME.format(workflow=call.run.workflow_name)]
        system = "\n\n".join(p for p in parts if p)
        if TEAM_RULES not in system:
            system += "\n\n" + TEAM_RULES
        system += "\n\n" + approvals.HOW_TO_ASK
        system += "\n\n" + untrusted.RULES
        system += "\n\n" + memory.prompt_section(call.db, call.project.id)
        return system

    def _charge(self, call: StepCall, key_id: int, model: str, usage) -> None:
        row = record_usage(call.db, model, usage.input_tokens, usage.output_tokens, llm_key_id=key_id)
        call.record.model = model
        call.record.tokens_in = row.tokens_in
        call.record.tokens_out = row.tokens_out
        call.record.cost_micros = row.cost_micros
        call.db.commit()


@dataclass
class WebhookSteps:
    defaults: Settings | None = None
    transport: object | None = None  # an httpx transport for tests; None means the real network

    def __call__(self, call: StepCall) -> str:
        settings = self.defaults
        if settings is None:
            raise StepError("Flows aren't set up on this AgentDesk.", retryable=False)
        try:
            url = flows.check_url(call.step.url, settings.flow_allowed_hosts)
            secret = settings.flow_secret.get_secret_value() if settings.flow_secret else ""
            headers = flows.webhook_headers(secret)
        except (flows.UrlNotAllowed, flows.FlowNotConfigured) as exc:
            raise StepError(str(exc), retryable=False) from None
        payload = {
            "workflow": call.run.workflow_name, "run_id": call.run.id, "step": call.step.id,
            "project_id": call.project.id, "project": call.project.name, "test": call.run.test, "text": call.text,
        }
        try:
            result = call_webhook(url, payload, headers, settings.flow_timeout_seconds, transport=self.transport)
        except FlowCallError as exc:
            raise StepError(exc.message) from None
        return redact(result.text, [secret])


def approval_steps(call: StepCall) -> str:
    """Ask the owner in chat, then pause. The run carries on when they decide (see resume_after_approval)."""
    name = call.run.workflow_name
    approval = approvals.request(
        call.db, call.project.id, f"Workflow {name}, step {call.step.id}: {call.text}", kind="workflow_approval"
    )
    call.record.approval_id = approval.id
    call.db.add(Message(
        project_id=call.project.id, sender_type="system",
        content=f"@flow:{name} is waiting for your approval: {call.text}", approval_id=approval.id,
    ))
    call.db.commit()
    raise Pause()


def executors(
    runner_factory: RunnerFactory, cipher: KeyCipher, defaults: Settings | None, transport: object | None = None
) -> dict[str, Executor]:
    """The step types this AgentDesk can run."""
    return {
        "agent": AgentSteps(runner_factory, cipher, defaults),
        "webhook": WebhookSteps(defaults, transport),
        "approval": approval_steps,
    }


def engine_for(db, state) -> Engine:
    """The engine with this app's step executors."""
    return Engine(db, executors(
        state.runner_factory, state.cipher, state.settings, getattr(state, "flow_transport", None)
    ))


def waiting_step(db, approval: Approval) -> WorkflowStepRun | None:
    """The workflow step waiting on this approval, if one is."""
    return db.scalar(select(WorkflowStepRun).where(
        WorkflowStepRun.approval_id == approval.id, WorkflowStepRun.status == "waiting"
    ))


def retry_run(state, run_id: int) -> None:
    """Background entry point: carry on a run whose retry was already claimed (Engine.claim_retry)."""
    with state.db.SessionLocal() as db:
        tenancy.bind_to_workflow_run(db, run_id)
        run = db.get(WorkflowRun, run_id)
        if run is not None and run.status == "running":
            report_to_chat(db, state, engine_for(db, state).advance(run))


def resume_after_approval(state, step_run_id: int, approved: bool) -> None:
    """Background entry point: carry a workflow run on (or stop it) once its approval is decided."""
    with state.db.SessionLocal() as db:
        record = db.get(WorkflowStepRun, step_run_id)
        if record is None:
            return
        tenancy.bind_to_workflow_run(db, record.run_id)
        report_to_chat(db, state, engine_for(db, state).resume(record, approved))


def report_to_chat(db, state, workflow_run: WorkflowRun) -> None:
    """AD-117: a workflow started from chat that finished later (after an approval or a retry) says so there."""
    from app.chat.service import ChatService
    from app.models import Run

    chat_run = db.scalar(select(Run).where(Run.workflow_run_id == workflow_run.id))
    if chat_run is None or workflow_run.status == "waiting":
        return
    service = ChatService(db, state.runner_factory, state.cipher, defaults=state.settings)
    service.task_id = chat_run.task_id
    service.workflow_outcome(chat_run, workflow_run)
