#!/usr/bin/env bash
# Start a throwaway AgentDesk backend for the end-to-end tests (AD-131).
# It uses the offline stub runner, a fresh database in a temporary folder and secrets made up for this run,
# so it never touches your real database, keys or the Claude API.
set -euo pipefail
cd "$(dirname "$0")/../../backend"
PYTHON="${AGENTDESK_PYTHON:-python3}"
DATA_DIR="$(mktemp -d)"
trap 'rm -rf "$DATA_DIR"' EXIT

export AGENTDESK_DATABASE_URL="sqlite:///$DATA_DIR/e2e.db"
export AGENTDESK_PORT="${AGENTDESK_E2E_API_PORT:-8765}"
export AGENTDESK_RUNNER=stub
export AGENTDESK_BACKUP_ENABLED=false
export AGENTDESK_DAILY_SPEND_CAP_USD=5
export AGENTDESK_MASTER_KEY="$("$PYTHON" -c 'import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())')"
export AGENTDESK_SESSION_SECRET="$("$PYTHON" -c 'import secrets; print(secrets.token_urlsafe(32))')"

"$PYTHON" -c 'import os; from app.migrations import upgrade_to_head; upgrade_to_head(os.environ["AGENTDESK_DATABASE_URL"])'
exec "$PYTHON" -m app
