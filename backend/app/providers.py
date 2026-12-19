"""The LLM providers an owner can add a key for (AD-158).

Anthropic has its own runner. The others all speak the OpenAI chat completions API, so one runner serves them,
pointed at each provider's own address.
"""
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    # Where the OpenAI-compatible API lives. Empty for Anthropic, which has its own client.
    base_url: str = ""
    # The model a new key uses unless the owner picks another. Empty means the owner must pick one.
    default_model: str = ""
    # Ollama runs on the owner's own computer: it takes a server address and no key.
    needs_key: bool = True
    takes_base_url: bool = False
    # Runs cost nothing, so they never count toward the daily spend cap.
    free: bool = False


ANTHROPIC = Provider("anthropic", "Anthropic")
OPENAI = Provider("openai", "OpenAI", base_url="https://api.openai.com/v1", default_model="gpt-6.2-sol")
GEMINI = Provider(
    "gemini",
    "Google Gemini",
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    default_model="gemini-3.8-flash",
)
OLLAMA = Provider(
    "ollama",
    "Ollama",
    base_url="http://localhost:11434",
    default_model="llama3.2",
    needs_key=False,
    takes_base_url=True,
    free=True,
)
OPENROUTER = Provider("openrouter", "OpenRouter", base_url="https://openrouter.ai/api/v1")

PROVIDERS: dict[str, Provider] = {p.id: p for p in (ANTHROPIC, OPENAI, GEMINI, OLLAMA, OPENROUTER)}
PROVIDER_IDS = tuple(PROVIDERS)

# Prefix on the model name recorded for usage from a free provider, so cost tracking prices it at $0.
FREE_PREFIX = "ollama/"


def get(provider_id: str) -> Provider:
    return PROVIDERS[provider_id]


def model_for(provider_id: str, model: str | None, anthropic_default: str) -> str:
    """The model a key runs: the one the owner chose, else the provider's default."""
    if model:
        return model
    if provider_id == ANTHROPIC.id:
        return anthropic_default
    return PROVIDERS[provider_id].default_model


def api_base(provider_id: str, base_url: str | None) -> str:
    """The OpenAI-compatible API address for a key. Ollama serves that API under /v1."""
    provider = PROVIDERS[provider_id]
    root = (base_url or provider.base_url).rstrip("/")
    if provider_id == OLLAMA.id and not root.endswith("/v1"):
        root += "/v1"
    return root


def check_base_url(value: str) -> str | None:
    """Why an Ollama server address can't be used, or None when it's fine."""
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "Enter an address that starts with http:// or https://, such as http://localhost:11434."
    if parts.username or parts.password or parts.query or parts.fragment:
        return "Enter only the server address, such as http://localhost:11434."
    return None
