# AgentDesk

Projects with named AI agents you call with `@`. V1 runs on your laptop only, bound to `127.0.0.1`, with one owner account and your own LLM key.

> **Work in progress.** This README describes branch `AD-21-alembic-migrations` (AD-21, PR #1 of 83 stacked V1 pull requests), so it covers only what is built up to this point. It will be rewritten once V1 is approved and merged.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Schema: Jira AD-75.

## What this branch adds

**AD-21: Alembic migrations setup with backend skeleton**

There is a FastAPI backend skeleton and every schema change is an Alembic migration. A fresh SQLite database is built from migrations alone.

## Built so far

1. AD-21: Alembic migrations setup with backend skeleton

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
