"""The /agentdesk command people use in Discord (AD-156, AD-157).

Discord bots can read ordinary messages only through a live gateway connection and a privileged intent.
A slash command needs neither: Discord sends it to AgentDesk's interactions endpoint over https, like
Slack's events. The command is registered on the connected server only, so it shows up there at once.
"""
NAME = "agentdesk"

COMMAND = {
    "name": NAME,
    "type": 1,  # a slash command
    "description": "Talk to your AgentDesk agents",
    "contexts": [0],  # in servers only, not in DMs
    "options": [
        {
            "type": 1, "name": "ask", "description": "Send a message to an agent, like @ceo what's next?",
            "options": [{"type": 3, "name": "message", "description": "Start with an agent, like @ceo",
                         "required": True, "max_length": 2000}],
        },
        {
            "type": 1, "name": "link", "description": "Link your Discord account to your AgentDesk account",
            "options": [{"type": 3, "name": "code", "description": "The code from Settings > Connections in AgentDesk",
                         "required": True, "max_length": 12}],
        },
    ],
}


def register(discord, application_id: str, guild_id: str) -> None:
    """Add (or update) the command on one server. Registering it again replaces it, so it's safe to repeat."""
    discord.call("POST", f"/applications/{application_id}/guilds/{guild_id}/commands", json=COMMAND)


def invite_url(application_id: str) -> str:
    """Discord's page to add the bot to a server, allowed to see and post in channels and use its command."""
    # View Channels (1024) + Send Messages (2048) + Embed Links (16384) + Read Message History (65536)
    permissions = 1024 + 2048 + 16384 + 65536
    return (f"https://discord.com/oauth2/authorize?client_id={application_id}"
            f"&scope=bot+applications.commands&permissions={permissions}")
