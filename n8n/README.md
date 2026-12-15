# AgentDesk flows for n8n

Each file here is an n8n workflow that AgentDesk can run as `@flow:<name>`.
AgentDesk calls the workflow's webhook over HTTPS, sends the shared secret in the
`X-AgentDesk-Flow-Secret` header, and waits for the reply, which it posts in chat.

## Set up once

1. In n8n, add a **Header Auth** credential named `AgentDesk flow secret`:
   - Name: `X-AgentDesk-Flow-Secret`
   - Value: the same value as `AGENTDESK_FLOW_SECRET` in `backend/.env`
   The webhook refuses any call without this header.
2. Put your n8n host in `AGENTDESK_FLOW_ALLOWED_HOSTS`, for example `["n8n.example.com"]`.
   AgentDesk won't call any other host.

## Add a flow

1. In n8n, choose **Import from file** and pick the workflow file.
2. Open each node marked `YOUR_...` and fill it in (for example the GitHub owner and repository),
   and pick your credentials.
3. Activate the workflow and copy its **Production URL**.
4. In AgentDesk, add the flow to a project:
   `POST /api/projects/{project_id}/flows/starter/<name>` with `{"webhook_url": "<production URL>"}`.

## The flows

| Flow | File | What it does | How to call it |
|---|---|---|---|
| create-issue | `create-issue.json` | Opens a GitHub issue and replies with its number and link. | `@flow:create-issue` then lines `title: ...` and `body: ...` |
| daily-standup | `daily-standup.json` | Turns the task board into a standup summary: done since yesterday, doing, waiting for review, up next. | `@flow:daily-standup`, or ask `@scrum` for the standup |

Flows that change something outside AgentDesk, like create-issue, wait for your approval
before each run.
