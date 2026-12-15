"""Parse @ mentions from a chat message (AD-8).

Three forms:
  @cto               an agent in this project
  @website/cto       an agent in another project, by the project's slug
  @flow:standup      an n8n flow, by its registered name
"""
import re
from dataclasses import dataclass
from typing import Literal

Kind = Literal["agent", "project_agent", "flow"]

_HANDLE = r"[a-z][a-z0-9_-]{0,31}"
_SLUG = r"[a-z0-9][a-z0-9-]{0,63}"
_FLOW = r"[a-z0-9][a-z0-9_-]{0,63}"
_END = r"(?![a-z0-9_-])"

# Not after a word character, '.', '@' or '/', so email addresses and paths are not mentions.
_MENTION = re.compile(
    rf"(?<![\w.@/])@(?:flow:(?P<flow>{_FLOW}){_END}"
    rf"|(?P<project>{_SLUG})/(?P<scoped>{_HANDLE}){_END}"
    rf"|(?P<agent>{_HANDLE}){_END})",
    re.IGNORECASE,
)
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)


@dataclass(frozen=True)
class Mention:
    kind: Kind
    name: str  # agent handle or flow name
    project: str | None = None  # project slug, for project_agent

    @property
    def text(self) -> str:
        if self.kind == "flow":
            return f"@flow:{self.name}"
        if self.kind == "project_agent":
            return f"@{self.project}/{self.name}"
        return f"@{self.name}"


def parse_mentions(content: str) -> list[Mention]:
    """Mentions in order of first appearance, without repeats. Text in `code` is ignored."""
    stripped = _CODE.sub(lambda m: " " * len(m.group(0)), content)
    found: list[Mention] = []
    for m in _MENTION.finditer(stripped):
        if m.group("flow"):
            mention = Mention("flow", m.group("flow").lower())
        elif m.group("scoped"):
            mention = Mention("project_agent", m.group("scoped").lower(), m.group("project").lower())
        else:
            mention = Mention("agent", m.group("agent").lower())
        if mention not in found:
            found.append(mention)
    return found


def project_slug(name: str) -> str:
    """How a project is named in @project/agent: lower case, runs of other characters become '-'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:64]
