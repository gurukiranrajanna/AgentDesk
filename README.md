# AgentDesk

[![CI](https://github.com/gurukiranrajanna/AgentDesk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/gurukiranrajanna/AgentDesk/actions/workflows/ci.yml)

Projects with named AI agents you call with `@`. V1 runs on your laptop only, bound to `127.0.0.1`, with one owner account and your own LLM key: Anthropic, OpenAI, Google Gemini, OpenRouter, or a local Ollama model.

> **Work in progress.** This README describes branch `AD-159-per-agent-model`, a V2.1 branch on top of main (with AD-160). It will be rewritten once V2.1 is approved and merged.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Schema: Jira AD-75.

## What this branch adds

**AD-159: each agent can run on its own model**

Before: the model was set on the LLM key, so every agent in a project ran on the project's key and its one model.

After: each agent can pick one of your keys and, if you like, another model for that key. So @se1 and @tester can run on a free local Ollama model while @cto uses a paid one, in the same delegation chain. An agent with no key of its own runs on the project's key and model, as before, so existing projects keep working. The run log already shows the model of each step, so you can see which model answered.

- **Agents page:** every agent shows the model it runs on and a Paid or Free tag. The agent editor has a Model dropdown (Project's key, or one of your keys) and an optional model name for the chosen key.
- **Database:** migration `0035_agent_models` (after AD-160's `0034_evaluator`) adds `agents.llm_key_id` (set to NULL when the key is deleted) and `agents.model`. NULL means the project's key and that key's model.
- **Backend:** `key_for_agent` and `target_for_agent` in `backend/app/keys.py` pick the key and model for chat runs, workflow agent steps and AD-160's reviewer, so the reviewer can run on a cheaper model too. The agent API takes `llm_key_id` and `model` (send null to go back to the project's) and returns `runs_on` with the provider, model and whether it's paid. `/api/keys/providers` now says which providers are free.
- **Safety:** an agent can only be pointed at one of your own keys (AD-38). If the key's owner leaves the workspace, the agent falls back to the project's key instead of spending their money. A model name needs a key of the agent's own.
- **Tests:** `backend/tests/test_agent_models.py` (a chain that mixes a paid and a local model, the run log's model per step, key ownership, leaving the workspace, deleted keys, workflow steps) and `frontend/src/pages/project/AgentModels.test.tsx` (the picker, Paid and Free tags, going back to the project's key). Both key checks are in the security test checker.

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
20. AD-18: Stub runner for offline tests
21. AD-16: Test key action
22. AD-95: Timeouts and retries for LLM calls
23. AD-88: Send messages and read project chat history
24. AD-8: @mention parser and routing
25. AD-11: Run log
26. AD-10: Reply when an @handle matches nobody
27. AD-9: Delegation depth and step limits
28. AD-91: Stream agent replies over SSE
29. AD-73: Usage table and today's spend
30. AD-85: Token usage and cost on each run
31. AD-94: Settings API for the daily spend cap
32. AD-80: Enforce the daily spend cap
33. AD-70: Project memory table
34. AD-24: Project memory store
35. AD-26: Task model
36. AD-119: Task API for the board and detail
37. AD-22: Artifact model
38. AD-69: Artifact versions table
39. AD-93: Artifact save and versioning API
40. AD-71: Approvals table
41. AD-92: Approval requests and approve or reject API
42. AD-27: Approval card in chat
43. AD-23: Artifact states need owner approval
44. AD-72: Flows table
45. AD-31: N8n webhook URL allowlist
46. AD-32: Secret header on n8n webhook calls
47. AD-30: N8n webhook call in wait-for-result mode
48. AD-120: Flow registry and list API
49. AD-33: Create-issue flow
50. AD-34: Daily-standup flow
51. AD-76: Prompt-injection guard and approval for risky flows
52. AD-35: Nightly SQLite backup to a local folder
53. AD-115: Project summary endpoint
54. AD-96: Frontend project setup
55. AD-97: Login and first-run setup page
56. AD-98: Project list page
57. AD-99: Agent editor
58. AD-100: Add starter team button
59. AD-7: Project chat thread
60. AD-101: Streamed agent replies in chat
61. AD-102: Run log view
62. AD-103: LLM key entry in Settings
63. AD-104: Flow launcher
64. AD-105: Artifact list
65. AD-25: Artifact viewer with versions
66. AD-106: Approve or reject artifacts
67. AD-78: Task board
68. AD-29: Task detail page
69. AD-28: Approvals list
70. AD-107: Flows in the project sidebar
71. AD-108: Project header with counts and model
72. AD-79: Daily spend cap in Settings
73. AD-121: Tests for @ routing and chat
74. AD-122: Tests for projects, agents and the starter team
75. AD-123: Tests for run records, history and the error format
76. AD-124: Tests for artifacts and their states
77. AD-125: Tests for tasks and the board
78. AD-126: Tests for approvals
79. AD-127: Tests for flows and the launcher
80. AD-128: Security tests that fail when a control is removed
81. AD-129: Tests for the daily spend cap
82. AD-130: Tests for the runner, streaming and timeouts
83. AD-131: End-to-end browser test for the V1 demo
84. AD-139: CI workflow skeleton with backend, frontend and security jobs
85. AD-140: CI backend job with Ruff, pytest and a migration check
86. AD-141: CI frontend job with typecheck, ESLint, unit tests and build
87. AD-142: CI security job with gitleaks, pip-audit and npm audit
88. AD-143: Run the Playwright end-to-end test in CI on main only
89. AD-145: CI status badge at the top of the README
90. Fix: chat page crash in current Chrome (scroll effect returned a Promise)
91. Redesign: dark theme and chat-first project screen

V2, sprint 1 (users and workspaces):

1. AD-40: Postgres as the database, and a copy from V1 SQLite
2. AD-74: Workspaces, workspace members and an audit log of every change
3. AD-36: Projects belong to a workspace, with email invites
4. AD-37: Multi-user sign-up and login
5. AD-39: Owner, admin and member roles
6. AD-38: Workspace-scoped queries and isolation checks

V2, workspace follow-ups:

1. AD-116: List and revoke workspace invites
2. AD-109: Sign-up page for invited people
3. AD-110: Workspace members and invites page

V2, sprint 2 (cross-project mentions):

1. AD-41: Cross-project @ resolver
2. AD-42: Summon an agent into another project, with permissions
3. AD-43: Cross-project thread context
4. AD-44: Cross-project summon log
5. AD-45: Delegation tests across projects
6. AD-118: Summon log query API
7. AD-111: Audit log page
8. AD-46: Cross-project agent picker in chat

V2, sprint 3 (workflow engine):

1. AD-47: Workflow definition model
2. AD-48: Workflow runner with steps
3. AD-49: Step types: agent, webhook and approval
4. AD-50: Run history and retries
5. AD-51: Workflow engine tests
6. AD-117: Workflow save, list, publish and test-run API

V2, sprint 4 (visual builder):

1. AD-112: Workflow list page
2. AD-52: Visual canvas workflow builder
3. AD-53: Node configuration panel
4. AD-54: Save and publish workflows
5. AD-55: Test run from the builder
6. AD-56: Builder validation
7. AD-113: Workflow run history view
8. AD-132: Tests for the V2 workflow engine and builder

V2, sprint 5 (Slack):

1. AD-57: Slack app install and OAuth
2. AD-58: Slack mentions go to the same router as the web chat, with replies in a thread.
3. AD-59: approve or reject from Slack buttons, recorded in the approval log.
4. AD-60: Slack threads and project chats stay in step, both ways.
5. AD-61: new approvals and finished workflow runs are posted to a Slack channel you pick.
6. AD-114: Settings > Connections shows each chat app and how it stands.

V2, sprint 6 (Mobile and launch):

1. AD-64: the chat and approvals screens fit a phone screen.
2. AD-148: a hosted server's scheduled job takes the nightly backup through a protected endpoint.
3. AD-149: on Postgres, backups are pg_dump files in an S3-compatible bucket, with a restore command.
4. AD-66: a load test for the chat router, fixes for what broke under load, and a security checklist.
5. AD-133: acceptance tests for V2 users, workspaces and Slack (WhatsApp was later set aside for Discord).
6. AD-156: connect a Discord server and link its channels to projects (in place of WhatsApp).
7. AD-157: /agentdesk ask in Discord reaches the same agents as the web, with replies back in Discord.
8. AD-147: the backend deploys to Render as an always-on Docker service with Postgres, after CI passes.
9. AD-146: the frontend deploys to Vercel and forwards /api to the Render backend with the proxy secret.
10. AD-65: a hosting guide, a user guide and a launch checklist in docs/.

V2.1:

1. AD-158: LLM keys for OpenAI, Google Gemini, OpenRouter and a local Ollama, next to Anthropic, with a provider picker in Settings.
2. AD-152: Nightly backups run on Windows, with the tzdata dependency and a built-in UTC fallback.
3. AD-153: The AgentDesk logo and name at the top of the rail, and the logo as the tab icon.
4. AD-154: "The starter team is already here" shows as a tooltip on Add starter team.
5. AD-160: A reviewer agent checks other agents' replies, with its verdict in chat and on approval cards. Off by default.
6. AD-159: each agent can run on its own key and model, with a Paid or Free tag on the Agents page.

## Run it

### Backend

```bash
cd backend
python -m venv .venv .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env        # then fill in the values, see Settings below
alembic upgrade head        # builds the database from migrations (SQLite by default)
python -m app               # http://127.0.0.1:8000
pytest -q                   # backend tests
```

To use Postgres, set `AGENTDESK_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/agentdesk`. To run the tests on Postgres, set `AGENTDESK_TEST_POSTGRES_URL` to a server URL whose user may create databases, e.g. `postgresql+psycopg://postgres:postgres@localhost:5432/postgres`.

### Move a V1 install to Postgres

```bash
cd backend
alembic upgrade head    # bring the SQLite file up to the latest migration first
python -m app.dbcopy --source sqlite:///./agentdesk.db --target postgresql+psycopg://agentdesk:PASSWORD@localhost:5432/agentdesk
```

The copy builds the Postgres database from the migrations, refuses one that already has rows, and keeps every row and id (AD-40). Then set `AGENTDESK_DATABASE_URL` in `backend/.env` to the Postgres URL and start the app. Keep the SQLite file until you've checked everything is there.

### Settings

Settings come from `backend/.env` (never commit it). `backend/.env.example` explains each one. Variables on this branch: `AGENTDESK_MASTER_KEY`, `AGENTDESK_SESSION_SECRET`, `AGENTDESK_DATABASE_URL`, `AGENTDESK_RUNNER`, `AGENTDESK_LLM_TIMEOUT_SECONDS`, `AGENTDESK_LLM_MAX_RETRIES`, `AGENTDESK_MAX_STEPS_PER_MESSAGE`, `AGENTDESK_DAILY_SPEND_CAP_USD`, `AGENTDESK_OWNER_TIMEZONE`, `AGENTDESK_FLOW_ALLOWED_HOSTS`, `AGENTDESK_FLOW_SECRET`, `AGENTDESK_BACKUP_ENABLED`, `AGENTDESK_BACKUP_DIR`, `AGENTDESK_BACKUP_HOUR`, `AGENTDESK_BACKUP_KEEP`, `AGENTDESK_SIGNUP`, `AGENTDESK_PUBLIC_URL`, the `AGENTDESK_SLACK_` settings, the `AGENTDESK_DISCORD_` settings, `AGENTDESK_HOSTED`, `AGENTDESK_PROXY_SECRET` and `AGENTDESK_ALLOWED_HOSTS`.

Set `AGENTDESK_RUNNER=stub` to run everything offline with canned replies.

### Frontend

React, TypeScript, Vite and Tailwind, in `frontend/`. Start the backend on `127.0.0.1:8000` first; the dev server forwards `/api` to it, so the session cookie stays on one origin.

```bash
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173
npm run typecheck  # TypeScript
npm run lint:install   # once: ESLint's own packages, in lint/
npm run lint       # ESLint
npm test           # unit and component tests (Vitest)
npm run build      # type check and production build into dist/
npm run e2e        # end-to-end browser test of the V1 demo (Playwright)
```

Before the first `npm run e2e`, run `npx playwright install chromium`. The test starts its own backend with `python3`, so point `AGENTDESK_PYTHON` at the backend's virtualenv Python if `python3` doesn't have its packages.

## More

- `n8n/` holds the n8n flows AgentDesk runs as `@flow:<name>`. See `n8n/README.md` to set them up.
- `TESTING.md` maps each testing ticket to its tests.
- `python scripts/check_security_tests.py` (in `backend/`) checks that each security control has a test that fails without it.
- CI runs five jobs in parallel on every pull request and push to main: backend (Ruff, pytest, migrations on a fresh database), backend-postgres (the same tests and migrations on Postgres 18), frontend (typecheck, ESLint, unit tests, build), docker (builds the Render image and starts it against Postgres) and security (gitleaks, pip-audit, npm audit). Pushes to main also run the end-to-end browser test.
- Hosting: [docs/hosting.md](docs/hosting.md) puts AgentDesk on Render and Vercel, [docs/launch-checklist.md](docs/launch-checklist.md) lists what to check before inviting people, and [docs/user-guide.md](docs/user-guide.md) is for everyone using it.
