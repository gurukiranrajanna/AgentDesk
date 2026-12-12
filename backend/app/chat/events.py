"""Live chat events for server-sent events (AD-91).

Each owner message gets a stream that records every event from its runs:
a run starting, reply tokens, a run finishing, new messages, and done. A
browser can connect after posting and still sees everything from the start,
because the stream replays what it already has before waiting for more.
"""
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Event:
    name: str
    data: dict[str, Any]

    def sse(self) -> str:
        return f"event: {self.name}\ndata: {json.dumps(self.data, default=str)}\n\n"


@dataclass
class MessageStream:
    events: list[Event] = field(default_factory=list)
    done: bool = False
    _cond: threading.Condition = field(default_factory=threading.Condition)

    def publish(self, name: str, data: dict[str, Any]) -> None:
        with self._cond:
            self.events.append(Event(name, data))
            self._cond.notify_all()

    def close(self) -> None:
        with self._cond:
            if not self.done:
                self.events.append(Event("done", {}))
                self.done = True
            self._cond.notify_all()

    def wait(self, seen: int, timeout: float) -> tuple[list[Event], bool]:
        """Events after the first `seen`, waiting up to timeout for one. Also says whether the stream is done."""
        with self._cond:
            if len(self.events) <= seen and not self.done:
                self._cond.wait(timeout)
            return self.events[seen:], self.done


class StreamHub:
    """Streams for recent messages. Old finished streams are dropped to bound memory."""

    def __init__(self, keep: int = 200) -> None:
        self._streams: OrderedDict[int, MessageStream] = OrderedDict()
        self._keep = keep
        self._lock = threading.Lock()

    def open(self, message_id: int) -> MessageStream:
        with self._lock:
            stream = self._streams.setdefault(message_id, MessageStream())
            while len(self._streams) > self._keep:
                oldest_id, oldest = next(iter(self._streams.items()))
                if not oldest.done:
                    break
                del self._streams[oldest_id]
            return stream

    def get(self, message_id: int) -> MessageStream | None:
        with self._lock:
            return self._streams.get(message_id)
