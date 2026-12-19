# Hosting AgentDesk

This guide puts AgentDesk on the internet for your team: the backend and its database on Render, the web app on Vercel. It takes about half an hour. You need a GitHub account with this repository, a Render account and a Vercel account.

People open AgentDesk at the Vercel address. Vercel serves the web app and forwards every `/api` request to Render, adding a secret header. The backend on Render answers only requests that carry that header, so it can't be reached around Vercel.

## What it costs

On Render's pricing page (checked December 19, 2026):

- **Backend service** (`0.5c-512mb`, always on): $7 a month.
- **Postgres database** (`0.1c-256mb`): $6 a month, plus $0.30 per GB of storage.

Check Vercel's pricing page for the plan that fits how you'll use it. Your Anthropic API usage is billed by Anthropic, and AgentDesk's daily spend cap (Settings) limits it.

Render's free plan isn't used: it sleeps after 15 minutes without traffic and deletes its free database after 30 days.

## 1. Make two secrets

On your computer, run this twice and keep both values somewhere safe, such as a password manager:

```bash
python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

- The first is the **master key**. It encrypts the LLM keys AgentDesk stores. If it's lost, those keys can't be read and have to be entered again.
- The second is the **proxy secret**. Render and Vercel both need it.

## 2. Pick the web address

Decide the address people will open, for example `https://agentdesk.vercel.app` or your own domain. You can change it later. This is the **public URL**.

## 3. Deploy the backend on Render

1. In Render, choose **New > Blueprint** and connect this repository. Render reads `render.yaml` and shows a web service `agentdesk-api` and a database `agentdesk-db`, both in Singapore.
2. Render asks for three values:
   - `AGENTDESK_MASTER_KEY`: the master key from step 1.
   - `AGENTDESK_PROXY_SECRET`: the proxy secret from step 1.
   - `AGENTDESK_PUBLIC_URL`: the public URL from step 2.
3. Create the Blueprint. Render builds the Docker image, creates the database, runs the migrations and starts the service. Wait until the service shows **Live**.
4. Copy the service's address, such as `https://agentdesk-api.onrender.com`. Opening `/api/health` there shows `"status": "ok"`. Any other page there answers "Open AgentDesk at its usual address", which is expected.

From now on, every push to `main` deploys again once its CI checks pass.

## 4. Deploy the web app on Vercel

1. In Vercel, choose **Add New > Project** and import this repository.
2. Set **Root Directory** to `frontend`. Vercel reads `frontend/vercel.json`, which sets the build.
3. Under **Environment Variables**, add both, for Production (and Preview if you want pull request previews to work):
   - `AGENTDESK_API_URL`: the Render address from step 3, with no slash at the end.
   - `AGENTDESK_PROXY_SECRET`: the same proxy secret.
4. Deploy. If you use your own domain, add it under the project's **Domains**.
5. If the final address isn't the public URL you gave Render, change `AGENTDESK_PUBLIC_URL` in Render to match. Render restarts the service.

## 5. Create the owner account straight away

Open the public URL. The first visit offers **Create account** for the owner. Create it right away: until an owner exists, anyone who finds the address could create it.

Then add an LLM key under **Settings** (Anthropic, OpenAI, Google Gemini or OpenRouter; Ollama is for laptop installs only), and set a daily spend cap.

## 6. Invite your team

AgentDesk sends no email. Under **Team**, enter a colleague's email and role, then send them the invite link yourself. The link works once, for 7 days, and only for that email address. Sign-up stays invite-only unless you set `AGENTDESK_SIGNUP=open` in Render.

## 7. Optional: Slack and Discord

Both need the public URL, and each needs an app you make once in Slack or Discord. Add their settings in Render under **Environment**, then connect them under **Settings > Connections**.

- **Slack:** make an app at api.slack.com/apps. Set its OAuth redirect URL to `PUBLIC_URL/api/slack/oauth/callback`, its Events URL to `PUBLIC_URL/api/slack/events` and its Interactivity URL to `PUBLIC_URL/api/slack/interactions`. In Render, set `AGENTDESK_SLACK_CLIENT_ID`, `AGENTDESK_SLACK_CLIENT_SECRET` and `AGENTDESK_SLACK_SIGNING_SECRET` from the app's Basic Information page.
- **Discord:** make an application at discord.com/developers/applications. Set its Interactions Endpoint URL to `PUBLIC_URL/api/discord/interactions`. In Render, set `AGENTDESK_DISCORD_APPLICATION_ID` and `AGENTDESK_DISCORD_PUBLIC_KEY` (General Information) and `AGENTDESK_DISCORD_BOT_TOKEN` (Bot page).

## 8. Backups

Render backs up paid Postgres databases continuously, so you can restore to any moment in the past 3 days on a Hobby workspace (7 days on Pro), according to Render's Postgres backup page. For copies you control, AgentDesk can also send a `pg_dump` to an S3-compatible bucket every night (AD-148, AD-149). Set the `AGENTDESK_BACKUP_S3_` settings and `AGENTDESK_BACKUP_CRON_SECRET` in Render, and have a scheduled job (such as a Render cron job) call `POST PUBLIC_URL/api/backups/scheduled` with the header `Authorization: Bearer` and that secret. `backend/.env.example` explains each setting, and `python -m app.restore_backup` restores one.

## When something goes wrong

- **The Render service won't start:** its log says which setting is missing. `python -m app.hosted` names each one.
- **The web app shows errors on every page:** check that `AGENTDESK_API_URL` and `AGENTDESK_PROXY_SECRET` in Vercel match Render, then redeploy Vercel.
- **Signing in works but Slack or Discord can't connect:** `AGENTDESK_PUBLIC_URL` in Render must be the address people open, exactly.
