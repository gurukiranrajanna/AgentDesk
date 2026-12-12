# AgentDesk

Projects with named AI agents you call with `@`. V1 runs on your laptop only, bound to `127.0.0.1`, with one owner account and your own LLM key.

> **Work in progress.** This README describes branch `AD-20-localhost-binding-cors` (AD-20, PR #5 of 83 stacked V1 pull requests), so it covers only what is built up to this point. It will be rewritten once V1 is approved and merged.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Schema: Jira AD-75.

## What this branch adds

**AD-20: Bind to 127.0.0.1 only and lock CORS to localhost**

`python -m app` always listens on 127.0.0.1, CORS allows only localhost origins, and requests with a non-local Host header are rejected.

## Built so far

1. AD-21: Alembic migrations setup with backend skeleton
2. AD-67: Core tables for projects, agents, messages and runs
3. AD-68: Users and llm_keys tables with per-project key override
4. AD-77: Refuse to start without the master key and session secret
5. AD-20: Bind to 127.0.0.1 only and lock CORS to localhost

## Run it

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # then fill in the values, see Settings below
alembic upgrade head        # builds the SQLite database from migrations
python -m app               # http://127.0.0.1:8000
pytest -q                   # backend tests
```

### Settings

Settings come from `backend/.env` (never commit it). `backend/.env.example` explains each one. Variables on this branch: `AGENTDESK_MASTER_KEY`, `AGENTDESK_SESSION_SECRET`, `AGENTDESK_DATABASE_URL`.

## More

- CI runs the backend tests on every pull request.
