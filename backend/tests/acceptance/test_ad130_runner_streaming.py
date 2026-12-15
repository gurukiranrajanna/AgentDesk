"""AD-130 acceptance: the suite runs offline with the stub runner and a slow provider call stops at the timeout.
Covers AD-17, AD-18, AD-91, AD-95 (and the API behind the AD-101 streamed reply).
"""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.runners.factory import make_runner_factory
from tests.chat_helpers import messages, post, runs, setup_team


def events(client, url):
    out, name = [], None
    with client.stream("GET", url) as r:
        for line in r.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                out.append((name, json.loads(line[6:])))
    return out


def test_chat_and_streaming_work_with_the_network_switched_off(owner_client, stub, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("the test suite tried to use the network")

    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    pid = setup_team(owner_client)
    stub.script("Use SQLite for V1.")
    sent = post(owner_client, pid, "@cto which database?")
    got = events(owner_client, f"/api/projects/{pid}/messages/{sent['id']}/stream")
    assert next(n for n, _ in got) == "run" and got[-1][0] == "done"
    assert "".join(d["text"] for n, d in got if n == "token") == "Use SQLite for V1."
    assert messages(owner_client, pid)[-1]["content"] == "Use SQLite for V1."


@pytest.fixture
def slow_provider():
    """A local stand-in for the provider that takes 3 seconds to answer."""
    calls = []

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append(self.path)
            time.sleep(3)
            self.send_response(500)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", calls
    server.shutdown()


def test_slow_provider_call_stops_at_the_timeout_and_says_so_in_chat(owner_client, app, settings, slow_provider, monkeypatch):
    url, calls = slow_provider
    # The real Claude runner, with a short timeout and no retries.
    real = settings.model_copy(update={"runner": "claude", "llm_timeout_seconds": 0.5, "llm_max_retries": 0})
    app.state.runner_factory = make_runner_factory(real)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    pid = setup_team(owner_client)

    started = time.monotonic()
    post(owner_client, pid, "@cto hello")
    assert time.monotonic() - started < 2.5
    assert len(calls) == 1
    [run] = runs(owner_client, pid)
    assert run["status"] == "failed" and "did not answer in time" in run["error"]
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system" and "did not answer in time" in last["content"]
