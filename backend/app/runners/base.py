"""The AgentRunner interface (AD-17).

Everything above this layer (chat, delegation, flows) speaks only these types,
so the provider can be swapped and tests can run offline with a stub (AD-18).
"""
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class Turn:
    role: Role
    content: str


@dataclass(frozen=True)
class RunRequest:
    """One agent call: the agent's system prompt and the conversation so far."""

    system: str
    turns: Sequence[Turn]

    def __post_init__(self) -> None:
        if not self.turns:
            raise ValueError("a run needs at least one turn")
        if self.turns[-1].role != "user":
            raise ValueError("the last turn must come from the user")


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class RunResult:
    text: str
    model: str
    usage: Usage = field(default_factory=Usage)
    stop_reason: str = "end_turn"


class RunnerError(Exception):
    """A provider failure, reduced to a stable code and a message that is safe to show.

    The message never includes the key or the provider's raw response.
    """

    def __init__(self, code: str, message: str, *, model: str = "", usage: Usage | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        # Set when the provider still billed the call, as with a refusal (AD-85).
        self.model = model
        self.usage = usage


TextSink = Callable[[str], None]


@dataclass(frozen=True)
class Target:
    """Which provider and model a key runs on (AD-158). Empty fields mean the provider's defaults."""

    provider: str = "anthropic"
    model: str = ""
    base_url: str = ""


class AgentRunner(Protocol):
    def run(self, request: RunRequest, on_text: TextSink | None = None) -> RunResult:
        """Run one agent turn. If on_text is given, it receives the reply as it streams."""
        ...

    def check(self) -> str:
        """Make one cheap call that proves the key works. Returns the model name or raises RunnerError."""
        ...
