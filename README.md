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

## Frontend

React, TypeScript, Vite and Tailwind, in `frontend/`. Start the backend on `127.0.0.1:8000` first; the dev server forwards `/api` to it, so the session cookie stays on one origin.

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173
npm test           # unit and component tests (Vitest)
npm run build      # type check and production build into dist/
```
