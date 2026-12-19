# Launch checklist

Tick these off before you invite people to a hosted AgentDesk. [Hosting AgentDesk](hosting.md) explains each step.

## Before the first deploy

- [ ] V2's pull requests are reviewed and merged to `main`, and CI on `main` is green.
- [ ] The master key and the proxy secret are made and kept somewhere safe, such as a password manager.
- [ ] You know the address people will open (the public URL).

## Backend on Render

- [ ] The Blueprint from `render.yaml` is created, with the master key, proxy secret and public URL filled in.
- [ ] The service shows **Live**, and `/api/health` at its Render address shows `"status": "ok"`.
- [ ] Any other page at the Render address answers "Open AgentDesk at its usual address".
- [ ] Auto-deploy is set to deploy `main` after CI checks pass.

## Web app on Vercel

- [ ] The project's Root Directory is `frontend`.
- [ ] `AGENTDESK_API_URL` and `AGENTDESK_PROXY_SECRET` are set for Production.
- [ ] The public URL opens the sign-in page, and `AGENTDESK_PUBLIC_URL` on Render is exactly that address.

## First minutes

- [ ] The owner account is created straight away, before anyone else knows the address.
- [ ] An LLM key (Anthropic, OpenAI, Google Gemini or OpenRouter) is saved under Settings, and **Test key** passes.
- [ ] A daily spend cap is set.
- [ ] A test project with the starter team answers `@ceo hello`.
- [ ] Sign-up is still invite-only (`AGENTDESK_SIGNUP=invite`), unless you mean to open it.

## Safety and recovery

- [ ] Render's Postgres recovery window is understood (3 days on a Hobby workspace), or nightly bucket backups are set up.
- [ ] One backup has been restored into a scratch database, to prove it works.
- [ ] The checks in `docs/security-checklist.md` are reviewed.
- [ ] Branch protection on `main` is on, so nothing reaches production without CI (AD-144).

## Optional connections

- [ ] Slack: the app is made, its three addresses point at the public URL, and a linked channel answers `@AgentDesk @ceo hello`.
- [ ] Discord: the application is made, its Interactions Endpoint URL is saved, and `/agentdesk ask` answers in a linked channel.

## Invite the team

- [ ] Each person is invited under **Team** with the right role, and their link is sent to them.
- [ ] Everyone has [Using AgentDesk](user-guide.md).
