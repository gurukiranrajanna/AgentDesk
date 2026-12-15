"""Call an n8n webhook and wait for its result (AD-30)."""
import json
from dataclasses import dataclass

import httpx

MAX_RESULT_CHARS = 20_000
RESULT_KEYS = ("text", "summary", "message", "result")


class FlowCallError(Exception):
    """The webhook call failed; the message is safe to show in chat."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class FlowResult:
    text: str
    status_code: int


def call_webhook(
    url: str,
    payload: dict,
    headers: dict[str, str],
    timeout_seconds: float,
    transport: httpx.BaseTransport | None = None,
) -> FlowResult:
    """POST the payload and wait for the flow's answer. Redirects are not followed (AD-31)."""
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=False, transport=transport) as client:
            response = client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        raise FlowCallError(f"The flow didn't answer within {timeout_seconds:g} seconds.") from exc
    except httpx.HTTPError as exc:
        raise FlowCallError("The flow couldn't be reached. Check that n8n is running and the webhook is active.") from exc

    if response.is_redirect:
        raise FlowCallError("The flow answered with a redirect, which AgentDesk doesn't follow.")
    if response.status_code in (401, 403):
        raise FlowCallError("The flow refused the call. Check that AGENTDESK_FLOW_SECRET matches the flow's secret.")
    if not response.is_success:
        raise FlowCallError(f"The flow answered with HTTP {response.status_code}.")
    return FlowResult(text=_result_text(response), status_code=response.status_code)


def _result_text(response: httpx.Response) -> str:
    body = response.text
    if "json" in response.headers.get("content-type", ""):
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if isinstance(data, list) and len(data) == 1:
            data = data[0]  # n8n wraps a single item in a list
        if isinstance(data, dict):
            for key in RESULT_KEYS:
                if isinstance(data.get(key), str) and data[key].strip():
                    body = data[key]
                    break
            else:
                body = json.dumps(data, indent=2, ensure_ascii=False)
        elif data is not None:
            body = json.dumps(data, indent=2, ensure_ascii=False)
    body = body.strip() or "The flow finished without returning any text."
    if len(body) > MAX_RESULT_CHARS:
        body = body[:MAX_RESULT_CHARS] + "\n\n(The rest of the flow's answer was cut.)"
    return body
