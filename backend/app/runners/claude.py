"""AgentRunner backed by the Claude API, using the owner's own key (AD-17)."""
import anthropic

from app.runners.base import RunRequest, RunResult, RunnerError, TextSink, Usage

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeRunner:
    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 64000,
        effort: str = "medium",
        timeout: float = 120.0,
        max_retries: int = 2,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        # AD-95: a hard timeout on every call. The SDK retries transient failures
        # (timeouts, 429, 5xx, dropped connections) up to max_retries with backoff.
        limits = {"timeout": anthropic.Timeout(timeout, connect=min(timeout, 10.0)), "max_retries": max_retries}
        if client is None:
            client = anthropic.Anthropic(api_key=api_key, **limits)
        else:
            client = client.with_options(**limits)
        self._client = client
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort

    def run(self, request: RunRequest, on_text: TextSink | None = None) -> RunResult:
        try:
            # Streaming keeps long replies clear of HTTP timeouts and feeds the SSE chat (AD-91).
            with self._client.beta.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                system=request.system or anthropic.omit,
                messages=[{"role": t.role, "content": t.content} for t in request.turns],
                output_config={"effort": self.effort},
                # If the model declines on policy grounds, the API retries on its default fallback.
                betas=[FALLBACK_BETA],
                fallbacks="default",
            ) as stream:
                for text in stream.text_stream:
                    if on_text is not None:
                        on_text(text)
                message = stream.get_final_message()
        except anthropic.APIError as exc:
            raise provider_error(exc) from None

        if message.stop_reason == "refusal":
            raise RunnerError(
                "refused",
                "The model declined to answer this message.",
                model=message.model,
                usage=Usage(message.usage.input_tokens, message.usage.output_tokens),
            )
        text = "".join(block.text for block in message.content if block.type == "text")
        return RunResult(
            text=text,
            model=message.model,
            usage=Usage(message.usage.input_tokens, message.usage.output_tokens),
            stop_reason=message.stop_reason or "end_turn",
        )

    def check(self) -> str:
        """Look up the model with this key (AD-16). It costs no tokens and proves the key can use it."""
        try:
            return self._client.models.retrieve(self.model).id
        except anthropic.APIError as exc:
            raise provider_error(exc) from None


def provider_error(exc: anthropic.APIError) -> RunnerError:
    """Map SDK errors to stable codes. Most specific first; nothing from the response is echoed."""
    if isinstance(exc, anthropic.AuthenticationError):
        return RunnerError("bad_key", "The provider rejected the API key. Check it or add a new one.")
    if isinstance(exc, anthropic.PermissionDeniedError):
        return RunnerError("key_forbidden", "This API key is not allowed to use the model.")
    if isinstance(exc, anthropic.NotFoundError):
        return RunnerError("model_unavailable", "The model is not available to this API key.")
    if isinstance(exc, anthropic.RateLimitError):
        return RunnerError("rate_limited", "The provider is rate limiting this key. Try again shortly.")
    if isinstance(exc, anthropic.BadRequestError):
        return RunnerError("bad_request", "The provider could not accept this request.")
    if isinstance(exc, anthropic.APITimeoutError):
        return RunnerError("timeout", "The provider did not answer in time.")
    if isinstance(exc, anthropic.APIConnectionError):
        return RunnerError("provider_unreachable", "Could not reach the provider. Check the connection.")
    if isinstance(exc, anthropic.APIStatusError):
        return RunnerError("provider_error", f"The provider returned an error (HTTP {exc.status_code}).")
    return RunnerError("provider_error", "The provider call failed.")
