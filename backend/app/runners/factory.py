"""Builds the runner a run should use (AD-18).

AGENTDESK_RUNNER=stub swaps every provider call for the stub, so the app and
the test suite work offline with no key. AD-158: the key's provider picks the
runner: Claude for Anthropic, the OpenAI-compatible runner for the rest.
"""
from collections.abc import Callable

from app import providers
from app.config import Settings
from app.runners.base import AgentRunner, Target
from app.runners.stub import StubRunner

RunnerFactory = Callable[..., AgentRunner]  # (api_key, target: Target | None = None) -> AgentRunner


def make_runner_factory(settings: Settings) -> RunnerFactory:
    if settings.runner == "stub":
        stub = StubRunner()
        return lambda api_key, target=None: stub

    def build(api_key: str, target: Target | None = None) -> AgentRunner:
        target = target or Target()
        model = providers.model_for(target.provider, target.model, settings.llm_model)
        if target.provider == providers.ANTHROPIC.id:
            from app.runners.claude import ClaudeRunner

            return ClaudeRunner(
                api_key,
                model=model,
                max_tokens=settings.llm_max_tokens,
                effort=settings.llm_effort,
                timeout=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries,
            )
        from app.runners.openai_compat import OpenAICompatRunner

        return OpenAICompatRunner(
            api_key,
            provider=target.provider,
            model=model,
            base_url=providers.api_base(target.provider, target.base_url),
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )

    return build
