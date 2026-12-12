"""ORM models. The schema follows the agreed V1 design in Jira AD-75."""
from datetime import UTC, datetime

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)  # stored as naive UTC


__all__ = ["Base", "utcnow"]
