import pytest

from app.runners import RunnerError, RunRequest, Turn
from app.runners.claude import ClaudeRunner
from tests.fake_claude import error_response, fake_client, replying


def request(text="Hello"):
    return RunRequest(system="You are @cto.", turns=[Turn("user", text)])


def test_reply_comes_back_through_the_interface():
    handler = replying("Hi ", "there")
    runner = ClaudeRunner("unused", client=fake_client(handler))
    result = runner.run(request())
    assert result.text == "Hi there"
    assert result.usage.input_tokens == 12 and result.usage.output_tokens == 7
    assert result.model == "claude-opus-5-5"


def test_reply_streams_to_the_sink():
    chunks = []
    ClaudeRunner("unused", client=fake_client(replying("a", "b", "c"))).run(request(), on_text=chunks.append)
    assert chunks == ["a", "b", "c"]


def test_request_shape():
    handler = replying("ok")
    ClaudeRunner("unused", client=fake_client(handler), effort="low").run(
        RunRequest(system="sys", turns=[Turn("user", "one"), Turn("assistant", "two"), Turn("user", "three")])
    )
    body = handler.seen[0]
    assert body["model"] == "claude-opus-5-5"
    assert body["system"] == "sys"
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["output_config"] == {"effort": "low"}
    assert body["stream"] is True
    assert body["fallbacks"] == "default"
    assert "thinking" not in body  # adaptive thinking is the model default


def test_refusal_is_an_error():
    runner = ClaudeRunner("unused", client=fake_client(replying("", stop_reason="refusal")))
    with pytest.raises(RunnerError) as exc:
        runner.run(request())
    assert exc.value.code == "refused"
    # The refusal was still billed, so the error carries what the call used (AD-85).
    assert exc.value.usage is not None and exc.value.model


@pytest.mark.parametrize(
    ("status", "kind", "code"),
    [
        (401, "authentication_error", "bad_key"),
        (403, "permission_error", "key_forbidden"),
        (404, "not_found_error", "model_unavailable"),
        (429, "rate_limit_error", "rate_limited"),
        (400, "invalid_request_error", "bad_request"),
        (529, "overloaded_error", "provider_error"),
    ],
)
def test_provider_errors_map_to_stable_codes(status, kind, code):
    runner = ClaudeRunner("unused", client=fake_client(lambda r: error_response(status, kind)), max_retries=0)
    with pytest.raises(RunnerError) as exc:
        runner.run(request())
    assert exc.value.code == code
    assert "nope" not in exc.value.message  # the provider's own text is not echoed


def test_request_validation():
    with pytest.raises(ValueError):
        RunRequest(system="", turns=[])
    with pytest.raises(ValueError):
        RunRequest(system="", turns=[Turn("assistant", "hi")])
