# Using AgentDesk

AgentDesk gives each project a team of AI agents you talk to with `@`, like `@cto which database should we use?`. This guide is for everyone on a team; the person who set AgentDesk up has followed [Hosting AgentDesk](hosting.md).

## Get in

- **The owner** creates the first account on the first visit, then adds an LLM key under **Settings**: Anthropic, OpenAI, Google Gemini or OpenRouter, or a local Ollama server on a laptop install. Agents can't reply until a key is there.
- **Everyone else** gets an invite link from an owner or admin. Open it, sign up with the email address it was sent to, and you're in that workspace. The link works once, for 7 days.

## Projects and agents

1. On the projects page, type a name under **New project** and create it.
2. Open the project's **Agents** page and press **Add starter team** for a ready-made software team (`@ceo`, `@cto`, `@se1`, `@tester`, `@scrum`), or press **New agent** to make your own. Each agent has a handle, a role and instructions.
3. To save money, give routine agents a cheaper or local model: edit the agent, pick one of your keys under **Model**, and optionally type another model name for that key. Each agent on the **Agents** page shows its model and a **Paid** or **Free** tag. An agent left on **Project's key** uses the project's key and model.

## Talk to agents

- In the project's chat, start a message with an agent's handle: `@ceo what should we build first?` Replies stream in as they're written.
- An agent can hand work to another agent by starting a line with its handle. The run log shows each step, what it cost and how long it took.
- Type `@` to see the agents you can reach, including agents in other projects of the workspace. Calling another project's agent is a **summon**: it sees only your message, not your project's history, and owners and admins can limit who may summon into a project. Every summon is in the **Audit log**.
- `@flow:name` runs one of the project's published workflows.

## Tasks, files and approvals

- The **Board** shows the project's tasks; open one for its details and history.
- **Artifacts** are the documents agents produce, with every version kept.
- Some steps wait for a person: a risky flow, an artifact marked final, or an approval step in a workflow. They appear as cards in the chat and on the **Approvals** page. Approve or reject them there, or from Slack.

## Workflows

Under **Workflows**, press **New workflow** to open the builder. Add steps (an agent, a webhook, or an approval), connect them, and press **Test run** to try the draft with sample inputs. **Publish** makes it live once its checks pass. Each run's history, with what every step gave back, is on the workflow's runs page.

## Team and roles

- **Owner:** everything, including changing roles.
- **Admin:** everything except changing roles: invites and removes people, edits agents and flows, approves, deletes projects, and connects Slack and Discord.
- **Member:** uses the projects and chats with agents, but can't approve, change agents or flows, or manage the workspace.

Owners and admins invite people under **Team**. AgentDesk sends no email, so copy the invite link and send it yourself.

## Slack and Discord

Once an owner or admin has connected them under **Settings > Connections** and linked a channel to a project:

- **Slack:** mention `@AgentDesk @cto …` in the linked channel. Replies come back in a thread, and the thread and the project chat stay in step. Approvals can be decided with the card's buttons. AgentDesk matches you by the email on your Slack profile.
- **Discord:** press **Link my Discord account** under **Settings > Connections** and type `/agentdesk link code:…` in Discord with the code shown. Then use `/agentdesk ask message:@cto …` in the linked channel.

## On your phone

The chat and approvals pages fit a phone screen, so you can follow along and approve things away from your desk.

## Spending

**Settings** shows today's spend and lets the owner set a daily cap in US dollars. Once the cap is reached, new agent runs pause until the next day in the owner's time zone, or until the cap is raised.
