"""Run AgentDesk on a hosted server: `python -m app.hosted` (AD-147).

`python -m app` stays laptop-only, on 127.0.0.1 (AD-20). This entry point listens on all addresses, because a
container host such as Render sends traffic in from outside the container. It refuses to start unless the
server is set up to be hosted safely:

- AGENTDESK_HOSTED is true (the Docker image sets it),
- AGENTDESK_PUBLIC_URL is an https address (the Vercel frontend, where people open AgentDesk),
- AGENTDESK_PROXY_SECRET is set, so only requests forwarded by that frontend are answered,
- the database is Postgres, because a container's own disk is wiped on each deploy.

One process serves everything: the nightly backup and the Slack notification loop run inside it.
"""
import os
import sys

import uvicorn

from app.backup_store import is_postgres
from app.config import Settings, get_settings, proxy_secret

LISTEN_ON = "0.0.0.0"  # a container must accept connections from the host's proxy
DEFAULT_PORT = 10000  # Render's default; the host sets PORT


def problems(settings: Settings) -> list[str]:
    """What stops this server from being hosted safely. Empty means it may start."""
    found = []
    if not settings.hosted:
        found.append("AGENTDESK_HOSTED must be true")
    if not settings.public_url.strip().lower().startswith("https://"):
        found.append("AGENTDESK_PUBLIC_URL must be the https address people open AgentDesk at")
    if not proxy_secret(settings):
        found.append("AGENTDESK_PROXY_SECRET must be set, the same value as on the Vercel frontend")
    if not is_postgres(settings.database_url):
        found.append("AGENTDESK_DATABASE_URL must be a Postgres database")
    return found


def main() -> None:
    settings = get_settings()
    found = problems(settings)
    if found:
        sys.exit("AgentDesk won't start as a hosted server: " + "; ".join(found) + ". See the README's Deploy section.")
    port = int(os.environ.get("PORT") or DEFAULT_PORT)
    uvicorn.run("app.main:create_app", factory=True, host=LISTEN_ON, port=port, proxy_headers=False, workers=1)


if __name__ == "__main__":
    main()
