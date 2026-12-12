import socket

import pytest

from app.config import Settings
from app.runners import RunnerError, RunRequest, Turn
from app.runners.claude import ClaudeRunner
from app.runners.factory import make_runner_factory
from app.runners.stub import StubRunner


def req(text="ping"):
    return RunRequest(system="sys", turns=[Turn("user", text)])


def test_echo_by_default():
    assert StubRunner().run(req("hello")).text == "(stub) hello"


def test_scripted_replies_in_order_then_echo():
    stub = StubRunner(["one", lambda r: r.turns[-1].content.upper()])
    assert stub.run(req()).text == "one"
    assert stub.run(req("two")).text == "TWO"
    assert stub.run(req("x")).text == "(stub) x"
    assert len(stub.requests) == 3


def test_scripted_error():
    stub = StubRunner([RunnerError("timeout", "slow")])
    with pytest.raises(RunnerError):
        stub.run(req())


def test_streams_whole_text():
    chunks = []
    StubRunner(["a b c"]).run(req(), on_text=chunks.append)
    assert "".join(chunks) == "a b c"


def test_factory_picks_runner():
    assert isinstance(make_runner_factory(Settings(runner="stub"))("k"), StubRunner)
    assert isinstance(make_runner_factory(Settings(runner="claude"))("sk-ant-x"), ClaudeRunner)


def test_suite_runs_offline(app, monkeypatch):
    """The app built for tests uses the stub, and the stub never opens a socket."""
    def no_network(*args, **kwargs):
        raise AssertionError("network used in tests")

    monkeypatch.setattr(socket, "create_connection", no_network)
    runner = app.state.runner_factory("sk-ant-anything")
    assert isinstance(runner, StubRunner)
    assert runner.run(req()).text
