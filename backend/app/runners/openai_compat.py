"""AgentRunner for providers that speak the OpenAI chat completions API (AD-158).

OpenAI, Google Gemini (its OpenAI-compatible endpoint), Ollama and OpenRouter all take the same streaming
request, so one runner serves them. Like the Claude runner, every call has a hard timeout, transient failures
are retried, and errors come back as stable codes whose messages never include the key or the provider's reply.
"""
import json
import time
from collections.abc import Iterator

import httpx

from app.providers import FREE_PREFIX, PROVIDERS
from app.runners.base import RunnerError, RunRequest, RunResult, TextSink, Usage

RETRY_STATUSES = {408, 409, 429, 500, 502, 503, 504}


class _Retry(Exception):
    def __init__(self, error: RunnerError) -> None:
        self.error = error


class OpenAICompatRunner:
    def __init__(
        self,
        api_key: str,
        *,
        provider: str,
        model: str,
        base_url: str,
        timeout: float = 120.0,
        max_retries: int = 2,
        client: httpx.Client | None = None,
        backoff: float = 0.5,
    ) -> None:
        self.provider = PROVIDERS[provider]
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.backoff = backoff
        headers = {"X-Title": "AgentDesk"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        limits = httpx.Timeout(timeout, connect=min(timeout, 10.0))
        if client is None:
            client = httpx.Client(timeout=limits, headers=headers)
        else:
            client.timeout = limits
            client.headers.update(headers)
        self._client = client

    # -- calls ---------------------------------------------------------------------------------------------

    def run(self, request: RunRequest, on_text: TextSink | None = None) -> RunResult:
        messages = [{"role": "system", "content": request.system}] if request.system else []
        messages += [{"role": t.role, "content": t.content} for t in request.turns]
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        attempt = 0
        while True:
            streamed = False

            def sink(text: str) -> None:
                nonlocal streamed
                streamed = True
                if on_text is not None:
                    on_text(text)

            try:
                return self._stream(body, sink)
            except _Retry as retry:
                # Once text has reached the chat, a retry would repeat it, so stop there.
                if streamed or attempt >= self.max_retries:
                    raise retry.error from None
                attempt += 1
                time.sleep(self.backoff * attempt)

    def check(self) -> str:
        """List the provider's models with this key (AD-16). It costs no tokens and proves the key works."""
        try:
            response = self._client.get(f"{self.base_url}/models")
        except httpx.TimeoutException:
            raise self._timeout() from None
        except httpx.TransportError:
            raise self._unreachable() from None
        if response.status_code >= 400:
            raise self._status_error(response.status_code)
        try:
            ids = {_bare(item["id"]) for item in response.json().get("data", [])}
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.model
        if ids and not ({self.model, f"{self.model}:latest"} & ids):
            raise RunnerError(
                "model_unavailable",
                f"This key works, but {self.provider.name} has no model called {self.model}. Change the model and test again.",
            )
        return self.model

    # -- streaming -----------------------------------------------------------------------------------------

    def _stream(self, body: dict, sink: TextSink) -> RunResult:
        parts: list[str] = []
        refusal: list[str] = []
        usage = Usage()
        model = self.model
        finish = "end_turn"
        try:
            with self._client.stream("POST", f"{self.base_url}/chat/completions", json=body) as response:
                if response.status_code >= 400:
                    error = self._status_error(response.status_code)
                    if response.status_code in RETRY_STATUSES:
                        raise _Retry(error)
                    raise error
                for chunk in _events(response.iter_lines()):
                    model = chunk.get("model") or model
                    if chunk.get("usage"):
                        u = chunk["usage"]
                        usage = Usage(int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0))
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            parts.append(delta["content"])
                            sink(delta["content"])
                        if delta.get("refusal"):
                            refusal.append(delta["refusal"])
                        if choice.get("finish_reason"):
                            finish = _stop_reason(choice["finish_reason"])
        except httpx.TimeoutException:
            raise _Retry(self._timeout()) from None
        except httpx.TransportError:
            raise _Retry(self._unreachable()) from None

        recorded = self._recorded(model)
        if refusal and not parts:
            raise RunnerError("refused", "The model declined to answer this message.", model=recorded, usage=usage)
        return RunResult(text="".join(parts), model=recorded, usage=usage, stop_reason=finish)

    def _recorded(self, model: str) -> str:
        """The model name kept with the run. A free provider's runs are marked so they're priced at $0."""
        model = _bare(model)
        return f"{FREE_PREFIX}{model}" if self.provider.free else model

    # -- errors --------------------------------------------------------------------------------------------

    def _status_error(self, status: int) -> RunnerError:
        if status == 401:
            return RunnerError("bad_key", "The provider rejected the API key. Check it or add a new one.")
        if status == 403:
            return RunnerError("key_forbidden", "This API key is not allowed to use the model.")
        if status == 404:
            return RunnerError("model_unavailable", "The model is not available to this API key.")
        if status == 429:
            return RunnerError("rate_limited", "The provider is rate limiting this key. Try again shortly.")
        if status in (400, 422):
            return RunnerError("bad_request", "The provider could not accept this request.")
        if status == 408:
            return self._timeout()
        return RunnerError("provider_error", f"The provider returned an error (HTTP {status}).")

    def _timeout(self) -> RunnerError:
        return RunnerError("timeout", "The provider did not answer in time.")

    def _unreachable(self) -> RunnerError:
        if not self.provider.needs_key:
            return RunnerError(
                "provider_unreachable",
                f"Could not reach {self.provider.name} at {self.base_url.removesuffix('/v1')}. Check that it's running.",
            )
        return RunnerError("provider_unreachable", "Could not reach the provider. Check the connection.")


def _events(lines: Iterator[str]) -> Iterator[dict]:
    """The JSON objects in a server-sent event stream, up to [DONE]."""
    for line in lines:
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            return
        try:
            event = json.loads(data)
        except ValueError:
            continue
        if isinstance(event, dict):
            if event.get("error"):
                raise RunnerError("provider_error", "The provider call failed.")
            yield event


def _bare(model: str) -> str:
    """Gemini lists models as models/<name>; the request uses the bare name."""
    return model.removeprefix("models/")


def _stop_reason(finish_reason: str) -> str:
    return {"stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}.get(finish_reason, finish_reason)
