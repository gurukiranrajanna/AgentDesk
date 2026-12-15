import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import anthropic
import httpx2
import pytest

from app.config import Settings
from app.runners import RunnerError, RunRequest, Turn
from app.runners.claude import ClaudeRunner
from app.runners.factory import make_runner_factory
from tests.fake_claude import fake_client, sse_body

REQ = RunRequest(system="", turns=[Turn("user", "hi")])


@pytest.fixture
def slow_server():
    """A local provider that takes 3 seconds to answer."""
    calls = []

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append(self.path)
            time.sleep(3)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", calls
    server.shutdown()


def test_slow_provider_call_stops_at_the_timeout(slow_server):
    url, calls = slow_server
    client = anthropic.Anthropic(
        api_key="sk-ant-test", base_url=url, http_client=anthropic.DefaultHttpxClient(trust_env=False)
    )
    runner = ClaudeRunner("unused", client=client, timeout=0.3, max_retries=0)
    started = time.monotonic()
    with pytest.raises(RunnerError) as exc:
        runner.run(REQ)
    assert time.monotonic() - started < 2
    assert exc.value.code == "timeout"
    assert exc.value.message == "The provider did not answer in time."
    assert len(calls) == 1


def test_transient_failures_are_retried_a_limited_number_of_times():
    attempts = []

    def flaky(request):
        attempts.append(1)
        if len(attempts) < 3:
            raise httpx2.ConnectError("dropped")
        return httpx2.Response(200, content=sse_body(["ok"]), headers={"content-type": "text/event-stream"})

    assert ClaudeRunner("x", client=fake_client(flaky), max_retries=2).run(REQ).text == "ok"
    assert len(attempts) == 3


def test_retries_give_up_after_the_limit():
    attempts = []

    def down(request):
        attempts.append(1)
        raise httpx2.ConnectError("down")

    with pytest.raises(RunnerError) as exc:
        ClaudeRunner("x", client=fake_client(down), max_retries=1).run(REQ)
    assert exc.value.code == "provider_unreachable"
    assert len(attempts) == 2


def test_bad_key_is_not_retried():
    attempts = []

    def unauthorised(request):
        attempts.append(1)
        return httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": ""}})

    with pytest.raises(RunnerError):
        ClaudeRunner("x", client=fake_client(unauthorised), max_retries=3).run(REQ)
    assert len(attempts) == 1


def test_settings_reach_the_client():
    runner = make_runner_factory(Settings(runner="claude", llm_timeout_seconds=45, llm_max_retries=4))("sk-ant-x")
    assert runner._client.max_retries == 4
    assert runner._client.timeout.read == 45
    assert runner._client.timeout.connect == 10


def test_defaults():
    s = Settings()
    assert s.llm_timeout_seconds == 120 and s.llm_max_retries == 2
