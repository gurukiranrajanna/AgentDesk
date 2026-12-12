"""An offline Claude API for tests: a mock HTTP transport that speaks the Messages SSE format."""
import json

import anthropic
import httpx2


def sse_body(
    text_parts: list[str],
    *,
    model: str = "claude-opus-5-5",
    stop_reason: str = "end_turn",
    input_tokens: int = 12,
    output_tokens: int = 7,
) -> bytes:
    def event(name: str, data: dict) -> str:
        return f"event: {name}\ndata: {json.dumps(data)}\n\n"

    out = [
        event("message_start", {"type": "message_start", "message": {
            "id": "msg_test", "type": "message", "role": "assistant", "model": model, "content": [],
            "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": input_tokens, "output_tokens": 0},
        }}),
        event("content_block_start", {"type": "content_block_start", "index": 0,
                                      "content_block": {"type": "text", "text": ""}}),
    ]
    for part in text_parts:
        out.append(event("content_block_delta", {"type": "content_block_delta", "index": 0,
                                                 "delta": {"type": "text_delta", "text": part}}))
    out += [
        event("content_block_stop", {"type": "content_block_stop", "index": 0}),
        event("message_delta", {"type": "message_delta",
                                "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                                "usage": {"output_tokens": output_tokens}}),
        event("message_stop", {"type": "message_stop"}),
    ]
    return "".join(out).encode()


def error_response(status: int, error_type: str) -> httpx2.Response:
    return httpx2.Response(status, json={"type": "error", "error": {"type": error_type, "message": "nope"}})


def fake_client(handler, **kwargs) -> anthropic.Anthropic:
    kwargs.setdefault("max_retries", 0)
    return anthropic.Anthropic(
        api_key="sk-ant-test-0000",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
        **kwargs,
    )


def replying(*parts: str, **kwargs):
    """A handler that records each request body and answers with the given text."""
    seen: list[dict] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, content=sse_body(list(parts), **kwargs),
                               headers={"content-type": "text/event-stream"})

    handler.seen = seen
    return handler
