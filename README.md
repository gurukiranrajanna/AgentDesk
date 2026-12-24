# AgentDesk

[![CI](https://github.com/gurukiranrajanna/AgentDesk/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/gurukiranrajanna/AgentDesk/actions/workflows/ci.yml)

AgentDesk gives each project a team of named AI agents you talk to with `@`, like `@cto which database should we use?`. Agents hand work to each other, write artifacts, move tasks on a board and ask a person before anything risky. A team can share one workspace with roles, run workflows built on a visual canvas, and reach the same agents from Slack or Discord.

It runs on your laptop (SQLite, one owner, bound to `127.0.0.1`) or hosted for a team (Postgres on Render, the web app on Vercel). Every agent runs on your own LLM key: Anthropic, OpenAI, Google Gemini, OpenRouter, or a local Ollama model.

Plan and decisions: the Confluence page "AgentDesk: Decisions, V1 and V2 plan". Tickets: Jira project AD.

## Contents

- [Features](#features)
- [Run it locally](#run-it-locally)
- [Configuration](#configuration)
- [Model providers](#model-providers)
- [Slack and Discord](#slack-and-discord)
- [Hosting on Render and Vercel](#hosting-on-render-and-vercel)
- [Backups](#backups)
- [Tests and CI](#tests-and-ci)
- [Repository layout](#repository-layout)
- [Where each feature came from](#where-each-feature-came-from)

## Features

**Projects and agents**

- Projects, each with its own agents. Every agent has a unique `@handle`, a role and instructions.
- **Add starter team** creates a ready-made software team: `@ceo`, `@cto`, `@se1`, `@tester` and `@scrum`.
- Each agent can run on its own key and model, so routine agents can use a cheaper or local model. The Agents page shows each agent's model with a **Paid** or **Free** tag. An agent left on **Project's key** uses the project's key.
- An optional **reviewer** agent reads every other agent's reply and leaves a verdict under it in chat and on approval cards. It's off until you pick one on the Agents page.

**Chat**

- Start a message with a handle to call an agent. Replies stream in as they're written.
- An agent hands work to another by starting a line with its handle. Limits on delegation depth and steps per message stop loops.
- Type `@` to see every agent you can reach, including agents in other projects of the workspace. Calling another project's agent is a **summon**: it sees only your message, owners and admins can limit who may summon into a project, and every summon is logged.
- `@flow:name` runs a published workflow or an n8n flow.
- A run log shows each step, its tokens, cost and time.

**Work and approvals**

- A task **Board** with a detail page and history for each task.
- **Artifacts**: documents agents write, with every version kept. Marking one final needs a person's approval.
- **Approvals**: risky steps wait for a person, as cards in chat and on the Approvals page. Read-only steps (reading a file, artifacts, tasks or project memory) go ahead on their own and the chat says so. Every other kind, including any kind AgentDesk doesn't know, still asks, and each card says why it asks.
- Project memory that agents can read and write.
- A daily spend cap in US dollars. Once it's reached, new runs pause until the next day in the owner's time zone. Ollama runs cost nothing and don't count.

**Teams and workspaces**

- Multi-user sign-up and login. Projects belong to a workspace, and every query is scoped to it.
- Owner, admin and member roles. Owners and admins invite people under **Team**; AgentDesk sends no email, so you send the invite link yourself. A link works once, for 7 days, and only for the email it was made for.
- An **Audit log** page lists every change and summon in the workspace.

**Workflows**

- A visual canvas builder with agent, webhook and approval steps, a configuration panel for each step, validation, test runs with sample inputs, and publishing.
- Run history with each step's output, and retries.
- n8n flows called over HTTPS with a shared secret, limited to hosts you list.

**Everywhere else**

- Slack and Discord reach the same agents as the web chat (see [Slack and Discord](#slack-and-discord)).
- The chat and approvals screens fit a phone screen.
- Nightly backups: SQLite to a local folder, or Postgres `pg_dump` files in an S3-compatible bucket.

**Security**

- Secrets are required at startup. LLM keys are encrypted at rest and only their last four characters ever reach the browser. Keys are redacted from logs and run records.
- Hashed passwords, session cookies, CSRF protection, login rate limiting, security headers and a strict CSP. A laptop install binds to `127.0.0.1` with CORS locked to localhost.
- A prompt-injection guard on flows. On a hosted server the backend answers only requests that come through the Vercel proxy with its secret.
- `docs/security-checklist.md` lists the checks, and every security control has a test that fails when the control is removed.

## Run it locally

You need Python 3.11 or newer (CI uses 3.12) and Node 22.

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # macOS or Linux
# .\.venv\Scripts\Activate.ps1     # Windows PowerShell
pip install -e ".[dev]"
cp .env.example .env               # Windows: copy .env.example .env
```

Make the two required secrets. Run this twice and put the first value in `AGENTDESK_MASTER_KEY` and the second in `AGENTDESK_SESSION_SECRET` in `backend/.env`:

```bash
python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

Keep the master key somewhere safe. It encrypts the LLM keys AgentDesk stores, and if it's lost they have to be entered again. The backend refuses to start while either secret is empty.

Then build the database and start the server:

```bash
alembic upgrade head    # builds the database from migrations (SQLite by default)
python -m app           # http://127.0.0.1:8000
```

`http://127.0.0.1:8000/api/health` answers `"status": "ok"` when it's running.

### 2. Frontend

React, TypeScript, Vite and Tailwind, in `frontend/`. Start the backend first: the dev server forwards `/api` to `127.0.0.1:8000`, so the session cookie stays on one origin.

```bash
cd frontend
npm install
npm run dev             # http://127.0.0.1:5173
```

Open `http://127.0.0.1:5173`. The first visit offers **Create account** for the owner. Then add an LLM key under **Settings** and create a project.

If signing in fails with a 502 and Vite logs `http proxy error: /api/...`, the backend isn't running on port 8000. Check its terminal for a missing setting.

### Offline, with no key

Set `AGENTDESK_RUNNER=stub` in `backend/.env` and every agent answers with canned replies. The test suite runs this way.

### Postgres

Set `AGENTDESK_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/agentdesk` and run `alembic upgrade head`.

To move a V1 SQLite install to Postgres:

```bash
cd backend
alembic upgrade head    # bring the SQLite file up to the latest migration first
python -m app.dbcopy --source sqlite:///./agentdesk.db --target postgresql+psycopg://agentdesk:PASSWORD@localhost:5432/agentdesk
```

The copy builds the Postgres database from the migrations, refuses one that already has rows, and keeps every row and id. Then point `AGENTDESK_DATABASE_URL` at Postgres and start the app. Keep the SQLite file until you've checked everything is there.

## Configuration

Settings come from environment variables or `backend/.env` (never commit it). `backend/.env.example` explains each one. All names start with `AGENTDESK_`.

| Setting | Default | What it does |
| --- | --- | --- |
| `MASTER_KEY` | required | Encrypts stored LLM keys. |
| `SESSION_SECRET` | required | Signs session cookies. |
| `DATABASE_URL` | `sqlite:///./agentdesk.db` | SQLite or `postgresql+psycopg://...`. |
| `RUNNER` | `claude` | `stub` answers offline with canned replies. Otherwise each key's provider decides how agents run. |
| `LLM_MODEL` | `claude-opus-5-5` | Model for Anthropic keys that don't name one. |
| `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES` | `120`, `2` | When a provider call stops, and how often transient failures are retried. |
| `MAX_STEPS_PER_MESSAGE` | `12` | Agent runs allowed per message, handoffs included. |
| `CHAT_WORKERS`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `8`, `15`, `15` | Messages answered at once, and database connections. Keep workers below the pool size. |
| `DAILY_SPEND_CAP_USD`, `OWNER_TIMEZONE` | `5.00`, `UTC` | Starting spend cap and the time zone that decides when a day starts. Both can be changed in Settings. |
| `FLOW_ALLOWED_HOSTS`, `FLOW_SECRET` | `[]`, empty | Hosts n8n flows may be called on (JSON list), and the secret sent with each call. |
| `BACKUP_*` | see [Backups](#backups) | Nightly backups. |
| `SIGNUP` | `invite` | `open` lets anyone sign up and get a workspace of their own. |
| `PUBLIC_URL` | empty | The https address people open. Needed for Slack, Discord and hosting. |
| `SLACK_*`, `DISCORD_*` | empty | See [Slack and Discord](#slack-and-discord). |
| `HOSTED`, `PROXY_SECRET`, `ALLOWED_HOSTS` | off | Hosted-server settings, see [Hosting](#hosting-on-render-and-vercel). |

## Model providers

Add keys under **Settings > LLM keys**. Pick the provider first; the form then asks for what that provider needs.

| Provider | What you enter | Default model |
| --- | --- | --- |
| Anthropic | API key (`sk-ant-...`) | `AGENTDESK_LLM_MODEL` |
| OpenAI | API key (`sk-...`) | `gpt-6.2-sol` |
| Google Gemini | API key (`AIza...`) | `gemini-3.8-flash` |
| OpenRouter | API key (`sk-or-...`) | you pick one |
| Ollama | server address, default `http://localhost:11434`, no key | `llama3.2` |

- Each saved key has a provider and a model, and you can change the model later without typing the key again. **Test key** checks the key and the chosen model without spending tokens.
- One key is the default. A project can use another key, and each agent can override both key and model.
- Anthropic uses its own runner. The others share an OpenAI-compatible runner with the same streaming, timeouts and retries.
- Known models are priced at list price. Ollama runs cost $0. Unknown models are priced at the highest listed rate, so the spend cap stops early rather than late.
- Ollama works only on a laptop install. A hosted server can't reach your computer, so it refuses Ollama keys.

## Slack and Discord

Both need `AGENTDESK_PUBLIC_URL` set to an https address that Slack or Discord can reach: your hosted address, or on a laptop a tunnel such as ngrok or Cloudflare Tunnel pointed at the web app. Each needs an app you make once. Owners and admins connect them under **Settings > Connections**, which shows how each one stands, and link channels to projects there.

**Slack**

1. Make an app at api.slack.com/apps. Set its OAuth redirect URL to `PUBLIC_URL/api/slack/oauth/callback`, its Events URL to `PUBLIC_URL/api/slack/events` and its Interactivity URL to `PUBLIC_URL/api/slack/interactions`.
2. Set `AGENTDESK_SLACK_CLIENT_ID`, `AGENTDESK_SLACK_CLIENT_SECRET` and `AGENTDESK_SLACK_SIGNING_SECRET` from the app's Basic Information page.
3. Connect Slack under **Settings > Connections** and link a channel to a project.

Then mention `@AgentDesk @cto ...` in the linked channel. Replies come back in a thread, and the thread and the project chat stay in step both ways. Approval cards have Approve and Reject buttons, recorded in the approval log. New approvals and finished workflow runs can be posted to a channel you pick. AgentDesk matches people by the email on their Slack profile.

**Discord**

1. Make an application at discord.com/developers/applications. Set its Interactions Endpoint URL to `PUBLIC_URL/api/discord/interactions`.
2. Set `AGENTDESK_DISCORD_APPLICATION_ID` and `AGENTDESK_DISCORD_PUBLIC_KEY` (General Information page) and `AGENTDESK_DISCORD_BOT_TOKEN` (Bot page).
3. Connect Discord under **Settings > Connections** and link its channels to projects.

Each person presses **Link my Discord account** under **Settings > Connections** and types `/agentdesk link code:...` in Discord with the code shown. Then `/agentdesk ask message:@cto ...` in a linked channel reaches the same agents as the web, with replies back in Discord.

## Hosting on Render and Vercel

**[docs/hosting.md](docs/hosting.md) has the full steps.** In short:

- The backend and its Postgres database run on Render from `render.yaml` (New > Blueprint). Render asks for `AGENTDESK_MASTER_KEY`, `AGENTDESK_PROXY_SECRET` and `AGENTDESK_PUBLIC_URL`, generates the session secret, runs the migrations before each deploy, and deploys `main` again after each push once CI passes. Render's pricing page listed $7 a month for the service and $6 a month for the database when this was set up (December 19, 2026).
- The web app runs on Vercel with Root Directory `frontend`. Set `AGENTDESK_API_URL` (the Render address, no trailing slash) and the same `AGENTDESK_PROXY_SECRET`. `frontend/vercel.json` forwards every `/api` request to Render with the secret in a header, and the backend answers nothing without it.
- The Docker image sets `AGENTDESK_HOSTED=true`. `python -m app.hosted` then checks for an https public URL, a Postgres database and a proxy secret of 32 characters or more, and names whatever is missing.
- Create the owner account as soon as the site is up: until an owner exists, anyone who finds the address could create it.

Before inviting people, go through [docs/launch-checklist.md](docs/launch-checklist.md). [docs/user-guide.md](docs/user-guide.md) is the guide for everyone using AgentDesk.

## Backups

- **Laptop (SQLite):** a nightly copy goes to `AGENTDESK_BACKUP_DIR` (default `./backups`) at `AGENTDESK_BACKUP_HOUR` in the owner's local time, keeping `AGENTDESK_BACKUP_KEEP` days. Set `AGENTDESK_BACKUP_ENABLED=false` to turn it off.
- **Postgres:** each backup is a `pg_dump` file in an S3-compatible bucket (AWS S3, Cloudflare R2, Backblaze B2, MinIO), set with the `AGENTDESK_BACKUP_S3_` settings. The server needs `pg_dump` installed.
- **Hosted:** set `AGENTDESK_BACKUP_CRON_SECRET` (32 characters or more) and have a scheduled job call `POST /api/backups/scheduled` with `Authorization: Bearer <secret>`. Setting it turns off the in-process nightly job.
- **Restore:** `python -m app.restore_backup --list`, then `python -m app.restore_backup NAME --into URL --yes`.

## Tests and CI

```bash
cd backend
pytest -q                                  # backend tests, offline with the stub runner
python scripts/check_security_tests.py     # switches off each security control and expects its tests to fail
```

To run the backend tests on Postgres too, set `AGENTDESK_TEST_POSTGRES_URL` to a server URL whose user may create databases, such as `postgresql+psycopg://postgres:postgres@localhost:5432/postgres`.

`scripts/load_test.py` load-tests the chat router against a running server started with `AGENTDESK_RUNNER=stub`; its opening comment shows the command.

```bash
cd frontend
npm run typecheck       # TypeScript
npm run lint:install    # once: ESLint's own packages, in lint/
npm run lint            # ESLint
npm test                # unit and component tests (Vitest)
npm run build           # type check and production build into dist/
npx playwright install chromium   # once
npm run e2e             # end-to-end browser test (Playwright)
```

The end-to-end test starts its own backend with the stub runner and a throwaway database, so it needs no key and doesn't touch your data. It uses `python3`; set `AGENTDESK_PYTHON` to the backend virtualenv's Python if `python3` doesn't have its packages.

`TESTING.md` maps each testing ticket to its tests. `backend/tests/acceptance/` holds an acceptance test per ticket.

CI runs on every pull request and push to `main`, with these jobs in parallel:

- **backend:** Ruff, pytest, and migrations on a fresh database.
- **backend-postgres:** the same tests and migrations on Postgres 18.
- **frontend:** typecheck, ESLint, unit tests and build.
- **docker:** builds the Render image and starts it against Postgres.
- **security:** gitleaks, pip-audit and npm audit.

Pushes to `main` also run the end-to-end browser test.

## Repository layout

```
backend/        FastAPI app (app/), Alembic migrations, tests, scripts, Dockerfile
frontend/       React app (src/), Playwright tests (e2e/), vercel.json
n8n/            n8n flows AgentDesk runs as @flow:<name>; n8n/README.md sets them up
docs/           hosting guide, user guide, launch and security checklists
render.yaml     Render Blueprint for the backend and database
TESTING.md      testing tickets and their tests
```

## Where each feature came from

Each feature was built on its own branch and pull request, one Jira ticket each.

- **V1, laptop install:** the core app, chat and @ routing, artifacts, tasks, approvals, n8n flows, the spend cap, security controls and their tests, and CI (AD-7 to AD-35, AD-67 to AD-73, AD-75 to AD-108, AD-115, AD-119 to AD-131, AD-139 to AD-145).
- **V2 sprint 1, users and workspaces:** AD-36 to AD-40, AD-74; follow-ups AD-109, AD-110, AD-116.
- **V2 sprint 2, cross-project mentions:** AD-41 to AD-46, AD-111, AD-118.
- **V2 sprint 3, workflow engine:** AD-47 to AD-51, AD-117.
- **V2 sprint 4, visual builder:** AD-52 to AD-56, AD-112, AD-113, AD-132.
- **V2 sprint 5, Slack:** AD-57 to AD-61, AD-114.
- **V2 sprint 6, mobile, Discord and launch:** AD-64 to AD-66, AD-133, AD-146 to AD-149, AD-156, AD-157.
- **V2.1:** AD-152 (Windows backups), AD-153 (logo), AD-154 (starter-team tooltip), AD-158 (more model providers), AD-159 (per-agent models), AD-160 (reviewer agent), AD-161 (read-only steps go ahead).

WhatsApp (AD-62, AD-63) is parked, with Discord in its place.
