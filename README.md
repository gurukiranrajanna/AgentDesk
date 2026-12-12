# AgentDesk

Projects with named AI agents you call with `@`. V1 runs on your laptop only, bound to `127.0.0.1`, with one owner account and your own LLM key.

> **Work in progress.** This README describes branch `AD-17-agent-runner` (AD-17, PR #19 of 83 stacked V1 pull requests), so it covers only what is built up to this point. It will be rewritten once V1 is approved and merged.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Schema: Jira AD-75.

## What this branch adds

**AD-17: AgentRunner interface and Claude runner**

An AgentRunner interface takes an agent's system prompt and the conversation, streams the reply, and returns the text with token usage. ClaudeRunner implements it with the owner's key on claude-opus-5-5 through the official anthropic SDK.

## Built so far

1. AD-21: Alembic migrations setup with backend skeleton
2. AD-67: Core tables for projects, agents, messages and runs
3. AD-68: Users and llm_keys tables with per-project key override
4. AD-77: Refuse to start without the master key and session secret
5. AD-20: Bind to 127.0.0.1 only and lock CORS to localhost
6. AD-89: Consistent API error format
7. AD-86: Health check endpoint
8. AD-19: Owner login with hashed password and session cookie
9. AD-81: CSRF protection for state-changing requests
10. AD-82: Login rate limiting
11. AD-84: Security headers and CSP
12. AD-12: Project CRUD
13. AD-87: Project delete cascade rules
14. AD-13: Agent CRUD with unique handle per project
15. AD-14: Software-team starter template
16. AD-90: Pydantic validation on every API input
17. AD-15: BYO LLM key encrypted at rest
18. AD-83: Redact secrets from logs and run records
19. AD-17: AgentRunner interface and Claude runner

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
