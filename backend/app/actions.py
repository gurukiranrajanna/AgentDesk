"""Which steps go ahead on their own and which ask the owner first (AD-161).

This is an ALLOWLIST. A step goes ahead without asking only if its kind is listed in SAFE, and every kind there
only reads. Anything else asks, including a kind nobody has listed yet, so forgetting to classify a new kind of
step makes it ask rather than run. It's the same rule as the flow address allowlist (AD-31).
"""
from dataclasses import dataclass

# Read-only kinds: they change nothing and send nothing outside AgentDesk.
SAFE: dict[str, str] = {
    "read_file": "Reading a file",
    "list_artifacts": "Listing artifacts",
    "read_artifact": "Reading an artifact",
    "list_tasks": "Listing tasks",
    "read_task": "Reading a task",
    "read_memory": "Reading the project's memory",
}

# Kinds that always ask, and why. The reason is shown on the approval card.
ASKS: dict[str, str] = {
    "call_flow": "Calling a flow sends a request outside AgentDesk.",
    "outbound_request": "It sends a request outside AgentDesk.",
    "write_artifact": "Writing an artifact changes saved work.",
    "approve_artifact": "Approving an artifact marks that version as final.",
    "workflow_approval": "The workflow has an approval step here.",
    "agent_request": "The agent asked first, as it must before anything that spends money, reaches people "
    "outside the team, deletes work or can't be undone.",
}
UNKNOWN = "AgentDesk doesn't know this kind of step, so it asks first to be safe."
MAX_KIND = 40


@dataclass(frozen=True)
class Decision:
    needs_approval: bool
    kind: str
    reason: str


def classify(kind: str | None) -> Decision:
    """Whether a step of this kind needs the owner's approval, and why. An unknown kind always does."""
    k = (kind or "").strip().lower()[:MAX_KIND]
    if k in SAFE:
        return Decision(False, k, f"{SAFE[k]} only reads, so it went ahead without asking.")
    if not k:
        return Decision(True, "agent_request", ASKS["agent_request"])
    return Decision(True, k, ASKS.get(k, UNKNOWN))
