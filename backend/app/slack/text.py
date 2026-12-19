"""Text between Slack and AgentDesk (AD-58).

Slack sends mentions and links in angle brackets and escapes &, < and >. Agents write Markdown, and Slack
reads its own "mrkdwn", which marks bold with one star and links with <url|text>.
"""
import html
import re

MAX_SLACK_TEXT = 39000  # Slack cuts a message at 40,000 characters

_USER = re.compile(r"<@([UW][A-Z0-9]+)(?:\|([^>]*))?>")
_CHANNEL = re.compile(r"<#[CG][A-Z0-9]+\|([^>]*)>")
_LINK = re.compile(r"<((?:https?|mailto):[^|>]+)(?:\|([^>]*))?>")
_SPECIAL = re.compile(r"<!(here|channel|everyone)(?:\|[^>]*)?>")


def from_slack(text: str, bot_user_id: str = "") -> str:
    """A Slack message as plain text for the chat: the app's own mention removed, links and names spelled out."""
    if bot_user_id:
        text = re.sub(rf"<@{re.escape(bot_user_id)}(?:\|[^>]*)?>", " ", text)
    text = _USER.sub(lambda m: "@" + (m.group(2) or m.group(1)), text)
    text = _CHANNEL.sub(lambda m: "#" + m.group(1), text)
    text = _LINK.sub(lambda m: m.group(1) if not m.group(2) or m.group(2) == m.group(1) else f"{m.group(2)} ({m.group(1)})", text)
    text = _SPECIAL.sub(lambda m: "@" + m.group(1), text)
    text = html.unescape(text)
    # Slack writes @ handles typed by people as plain text, so "@ceo" stays a mention for the router.
    return re.sub(r"[ \t]{2,}", " ", text).strip()


_FENCE = re.compile(r"```.*?```", re.DOTALL)
_BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.M)
_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_slack(markdown: str) -> str:
    """Markdown from an agent as Slack mrkdwn. Code blocks are left as they are."""
    parts, last = [], 0
    for m in _FENCE.finditer(markdown):
        parts.append(_convert(markdown[last:m.start()]))
        parts.append(_escape(m.group(0)))
        last = m.end()
    parts.append(_convert(markdown[last:]))
    text = "".join(parts)
    return text if len(text) <= MAX_SLACK_TEXT else text[:MAX_SLACK_TEXT] + "\n…(cut short; the rest is in AgentDesk)"


def _convert(text: str) -> str:
    text = _escape(text)
    text = _MD_LINK.sub(lambda m: f"<{m.group(2)}|{m.group(1)}>", text)
    text = _BOLD.sub(lambda m: f"*{m.group(1) or m.group(2)}*", text)
    return _HEADING.sub(lambda m: f"*{m.group(1).strip()}*", text)
