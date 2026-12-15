"""Keep secrets out of logs, run records and error messages (AD-83).

`redact()` replaces known secret values (keys in use, webhook secrets) with
their last four characters, and also catches anything that looks like a
provider key or bearer token.
"""
import logging
import re
from collections.abc import Iterable

PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),  # Anthropic keys
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),  # other sk- style keys
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}"),
    re.compile(r"(?i)((?:x-api-key|api[_-]?key|secret|password|token)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;]{6,}"),
]


def _mask(value: str) -> str:
    return "••••" + value[-4:] if len(value) >= 4 else "••••"


def redact(text: str, secrets: Iterable[str] = ()) -> str:
    if not text:
        return text
    for secret in sorted((s for s in secrets if s and len(s) >= 6), key=len, reverse=True):
        text = text.replace(secret, _mask(secret))
    for pattern in PATTERNS:
        if pattern.groups:
            text = pattern.sub(lambda m: m.group(1) + _mask(m.group(0)[len(m.group(1)) :]), text)
        else:
            text = pattern.sub(lambda m: _mask(m.group(0)), text)
    return text


class RedactingFilter(logging.Filter):
    """Logging filter that redacts every record's final message."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - a broken format string
            return True
        record.msg, record.args = redact(message), ()
        return True


def install_logging_filter() -> None:
    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for handler in root.handlers:
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(RedactingFilter())
