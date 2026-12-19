"""Saved n8n flows a project can run as @flow:name (AD-72)."""
import re
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Flow, Task, utcnow


class FlowUnavailable(Exception):
    """The flow can't be launched; message says why in plain words."""

    def __init__(self, name: str, reason: str):
        self.name = name
        self.reason = reason
        super().__init__(f"Flow '{name}' can't run: {reason}")


def get_flow(db: Session, project_id: int, name: str) -> Flow | None:
    return db.scalar(select(Flow).where(Flow.project_id == project_id, Flow.name == name))


def launchable(db: Session, project_id: int, name: str) -> Flow:
    """Return the flow if it can run now, else raise FlowUnavailable."""
    flow = get_flow(db, project_id, name)
    if flow is None:
        raise FlowUnavailable(name, "no flow with that name in this project")
    if not flow.enabled:
        raise FlowUnavailable(name, "it is turned off")
    return flow


class UrlNotAllowed(ValueError):
    """A webhook URL that is not on the allowlist (AD-31)."""


def check_url(url: str, allowed_hosts: list[str]) -> str:
    """Return the URL if it is an HTTPS address on an allowlisted host; raise UrlNotAllowed otherwise.

    Hosts match exactly (no wildcards), so an agent can't reach any other address.
    """
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
        parts.port  # noqa: B018 - raises on a malformed port
    except ValueError as exc:
        raise UrlNotAllowed("That isn't a valid web address.") from exc
    if parts.scheme != "https":
        raise UrlNotAllowed("Flow webhooks must use https.")
    if parts.username or parts.password:
        raise UrlNotAllowed("Flow webhook addresses can't carry a user name or password.")
    allowed = {h.strip().lower() for h in allowed_hosts if h.strip()}
    if not host or host not in allowed:
        raise UrlNotAllowed(
            f"{host or 'That address'} isn't on the flow allowlist. "
            "Add the host to AGENTDESK_FLOW_ALLOWED_HOSTS to allow it."
        )
    return url.strip()


SECRET_HEADER = "X-AgentDesk-Flow-Secret"
MIN_SECRET_LENGTH = 16


class FlowNotConfigured(RuntimeError):
    """Flows can't be called until the shared secret is set (AD-32)."""


def webhook_headers(secret: str | None) -> dict[str, str]:
    """Headers for every webhook call. Refuses to build them without a usable secret."""
    secret = (secret or "").strip()
    if len(secret) < MIN_SECRET_LENGTH:
        raise FlowNotConfigured(
            "Flows need a shared secret before they can run. Set AGENTDESK_FLOW_SECRET "
            f"(at least {MIN_SECRET_LENGTH} characters) in backend/.env and restart."
        )
    return {SECRET_HEADER: secret, "Content-Type": "application/json", "Accept": "application/json"}


def read_inputs(flow: Flow, text: str) -> dict[str, str]:
    """Pick the flow's inputs out of the message, written one per line as "name: value" (AD-120)."""
    return read_named_inputs(flow.name, flow.input_list, text)


def read_named_inputs(flow_name: str, specs: list[dict], text: str) -> dict[str, str]:
    """The same for any list of declared inputs; a workflow's too (AD-117)."""
    values: dict[str, str] = {}
    missing: list[str] = []
    for spec in specs:
        name = str(spec.get("name", ""))
        if not name:
            continue
        match = re.search(rf"^[ \t]*{re.escape(name)}[ \t]*:[ \t]*(.+?)[ \t]*$", text, re.MULTILINE | re.IGNORECASE)
        if match:
            values[name] = match.group(1)
        elif spec.get("required", True):
            missing.append(name)
    if missing:
        example = "\n".join(f"{m}: ..." for m in missing)
        raise FlowUnavailable(
            flow_name, f"it needs {', '.join(missing)}. Add a line for each, like:\n{example}"
        )
    return values


def board(db: Session, project_id: int) -> list[dict]:
    """The task board for a standup: open tasks, plus tasks finished in the last day (AD-34)."""
    since = utcnow() - timedelta(days=1)
    rows = db.scalars(select(Task).where(Task.project_id == project_id).order_by(Task.id)).all()
    return [
        {"title": t.title, "status": t.status, "owner": f"@{t.owner.handle}" if t.owner else None}
        for t in rows
        if t.status != "done" or (t.updated_at and t.updated_at >= since)
    ]
