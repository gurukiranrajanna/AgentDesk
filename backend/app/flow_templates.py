"""Starter flows that ship with AgentDesk; their n8n workflows live in the repo's n8n/ folder (AD-33, AD-34)."""

STARTER_FLOWS: dict[str, dict] = {
    "create-issue": {
        "description": "Open an issue in the project's GitHub repository. Write the title and body as lines "
        "'title: ...' and 'body: ...' under @flow:create-issue.",
        "inputs": [
            {"name": "title", "description": "Issue title", "required": True},
            {"name": "body", "description": "What the issue is about", "required": False},
        ],
        "needs_approval": True,  # it changes something outside AgentDesk (AD-76)
        "workflow_file": "n8n/create-issue.json",
    },
}
