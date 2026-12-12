"""Project memory (AD-24): facts the project's agents keep and see in later prompts.

A fact is saved when the owner adds it through the API, or when a message in the
chat (from the owner or an agent) has a line that starts with "Remember:".
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MemoryFact, Message

MAX_FACT_LENGTH = 1000
PROMPT_FACTS = 50  # the newest facts that go into each prompt
_REMEMBER_LINE = re.compile(r"^\s*remember:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)

HOW_TO_REMEMBER = (
    "To keep a fact for the whole team in later conversations, write it on its own line "
    "starting with \"Remember:\". Keep facts short, and never put keys or passwords in them."
)


def remember_lines(text: str) -> list[str]:
    """The facts a message asks to keep, in order, without repeats."""
    seen: list[str] = []
    in_code = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        m = None if in_code else _REMEMBER_LINE.match(line)
        if m:
            fact = m.group(1)[:MAX_FACT_LENGTH]
            if fact and fact not in seen:
                seen.append(fact)
    return seen


def add_fact(db: Session, project_id: int, content: str, source_message_id: int | None = None) -> MemoryFact | None:
    """Save a fact unless the project already has the same one. The caller commits."""
    content = content.strip()[:MAX_FACT_LENGTH]
    if not content:
        return None
    exists = db.scalar(
        select(MemoryFact.id).where(MemoryFact.project_id == project_id, MemoryFact.content == content)
    )
    if exists is not None:
        return None
    fact = MemoryFact(project_id=project_id, content=content, source_message_id=source_message_id)
    db.add(fact)
    return fact


def save_from_message(db: Session, message: Message) -> list[MemoryFact]:
    saved = [f for f in (add_fact(db, message.project_id, c, message.id) for c in remember_lines(message.content)) if f]
    if saved:
        db.commit()
    return saved


def facts(db: Session, project_id: int, limit: int | None = None) -> list[MemoryFact]:
    q = select(MemoryFact).where(MemoryFact.project_id == project_id).order_by(MemoryFact.id.desc())
    if limit is not None:
        q = q.limit(limit)
    return list(db.scalars(q).all())


def prompt_section(db: Session, project_id: int) -> str:
    """The memory block for an agent's system prompt."""
    rows = list(reversed(facts(db, project_id, PROMPT_FACTS)))
    if not rows:
        return "Project memory: nothing saved yet.\n" + HOW_TO_REMEMBER
    lines = "\n".join(f"- {f.content}" for f in rows)
    return f"Project memory (facts the team keeps, oldest first):\n{lines}\n{HOW_TO_REMEMBER}"
