"""Builds the runner a run should use (AD-18).

AGENTDESK_RUNNER=stub swaps every provider call for the stub, so the app and
the test suite work offline with no key.
"""
from collections.abc import Callable

from app.config import Settings
from app.runners.base import AgentRunner
from app.runners.stub import StubRunner

RunnerFactory = Callable[[str], AgentRunner]


def make_runner_factory(settings: Settings) -> RunnerFactory:
    if settings.runner == "stub":
        stub = StubRunner()
        return lambda api_key: stub

    def claude(api_key: str) -> AgentRunner:
        from app.runners.claude import ClaudeRunner

        return ClaudeRunner(
            api_key,
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            effort=settings.llm_effort,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )

    return claude
