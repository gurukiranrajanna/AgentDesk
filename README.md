# AgentDesk

Projects with named AI agents you call with `@`. V1 runs on your laptop only, bound to `127.0.0.1`, with one owner account and your own LLM key.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Schema: Jira AD-75.

## Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head     # builds the SQLite database from migrations
pytest -q
```
