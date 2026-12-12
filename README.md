# AgentDesk

Projects with named AI agents you call with `@`. V1 runs on your laptop only, bound to `127.0.0.1`, with one owner account and your own LLM key.

> **Work in progress.** This README describes branch `AD-68-users-and-keys-tables` (AD-68, PR #3 of 83 stacked V1 pull requests), so it covers only what is built up to this point. It will be rewritten once V1 is approved and merged.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Schema: Jira AD-75.

## What this branch adds

**AD-68: Users and llm_keys tables with per-project key override**

users and llm_keys exist, and a project uses its own key when set, otherwise the default key. Deleting a key clears the project's link and keeps the project.

## Built so far

1. AD-21: Alembic migrations setup with backend skeleton
2. AD-67: Core tables for projects, agents, messages and runs
3. AD-68: Users and llm_keys tables with per-project key override

## Run it

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head        # builds the SQLite database from migrations
uvicorn app.main:create_app --factory --host 127.0.0.1   # http://127.0.0.1:8000
pytest -q                   # backend tests
```

## More

- CI runs the backend tests on every pull request.
