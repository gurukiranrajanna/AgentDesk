"""A runner that never calls a provider (AD-18). Tests and offline development use it."""
from collections import deque
from collections.abc import Callable, Iterable

from app.runners.base import RunnerError, RunRequest, RunResult, TextSink, Usage

STUB_MODEL = "stub"

Reply = str | RunnerError | Callable[[RunRequest], str]


class StubRunner:
    """Answers with scripted replies in order, then with an echo of the last user turn.

    A scripted RunnerError is raised instead of answering, so failure paths can be tested.
    """

    def __init__(self, replies: Iterable[Reply] = ()) -> None:
        self._replies: deque[Reply] = deque(replies)
        self.requests: list[RunRequest] = []
        self.check_error: RunnerError | None = None
        # Tests may set a real model name to exercise cost tracking (AD-85).
        self.model = STUB_MODEL

    def script(self, *replies: Reply) -> None:
        self._replies.extend(replies)

    def run(self, request: RunRequest, on_text: TextSink | None = None) -> RunResult:
        self.requests.append(request)
        reply = self._replies.popleft() if self._replies else None
        if isinstance(reply, RunnerError):
            raise reply
        if callable(reply):
            reply = reply(request)
        text = reply if reply is not None else f"(stub) {request.turns[-1].content}"
        if on_text is not None:
            for word in _chunks(text):
                on_text(word)
        return RunResult(
            text=text,
            model=self.model,
            usage=Usage(input_tokens=_count(request), output_tokens=len(text.split())),
        )

    def check(self) -> str:
        if self.check_error is not None:
            raise self.check_error
        return self.model


def _chunks(text: str) -> list[str]:
    parts = text.split(" ")
    return [p + " " for p in parts[:-1]] + [parts[-1]]


def _count(request: RunRequest) -> int:
    return len(request.system.split()) + sum(len(t.content.split()) for t in request.turns)
