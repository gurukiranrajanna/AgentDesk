"""What each kind of workflow step does (AD-48).

An agent step asks one of the project's agents, with the step's prompt as the whole request: the agent
sees its own system prompt, the team rules and the project's memory, but not the chat. Its reply is the
step's output. The call draws on the project's key and the daily spend cap, like a chat run does.
"""
from dataclasses import dataclass

from sqlalchemy import select

from app import approvals, memory, untrusted
from app.chat.service import NO_KEY, daily_cap_message
from app.config import Settings
from app.crypto import KeyCipher
from app.keys import key_for_project
from app.models import Agent
from app.redact import redact
from app.runners import RunnerError, RunRequest, Turn
from app.runners.factory import RunnerFactory
from app.templates import TEAM_RULES
from app.usage import record_usage
from app.workflows.engine import Executor, StepCall, StepError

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
            raise StepError(f"there's no @{step.agent} in this project.")
        call.record.agent_id = agent.id
        over_cap = daily_cap_message(db, self.defaults)
        if over_cap is not None:
            raise StepError(over_cap)
        key = key_for_project(db, project)
        if key is None:
            raise StepError(NO_KEY)
        api_key = self.cipher.decrypt(key.encrypted_key)
        request = RunRequest(system=self._system(call, agent), turns=[Turn("user", call.text)])
        try:
            result = self.runner_factory(api_key).run(request)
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


def executors(runner_factory: RunnerFactory, cipher: KeyCipher, defaults: Settings | None) -> dict[str, Executor]:
    """The step types this AgentDesk can run."""
    return {"agent": AgentSteps(runner_factory, cipher, defaults)}
