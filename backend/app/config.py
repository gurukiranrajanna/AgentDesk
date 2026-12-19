"""Settings, read from environment variables prefixed AGENTDESK_.

Secrets come from the environment only (AD-77). They are SecretStr so they
never print in logs, reprs or tracebacks.
"""
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REQUIRED_SECRETS = {
    "master_key": "AGENTDESK_MASTER_KEY",
    "session_secret": "AGENTDESK_SESSION_SECRET",
}


class MissingSecretError(RuntimeError):
    """Raised at startup when a required secret is not set."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTDESK_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./agentdesk.db"
    port: int = 8000
    # Origins allowed by CORS. Only localhost addresses are accepted (AD-20).
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    master_key: SecretStr | None = None
    session_secret: SecretStr | None = None

    # Which runner answers agent messages: "claude" calls the API, "stub" works offline (AD-18).
    runner: Literal["claude", "stub"] = "claude"
    llm_model: str = "claude-opus-5-5"
    llm_max_tokens: int = 64000
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    # Every provider call stops after this many seconds without progress (AD-95).
    llm_timeout_seconds: float = 120.0
    # Transient failures (timeouts, 429, 5xx, dropped connections) are retried this many times.
    llm_max_retries: int = 2
    # Agent runs allowed per owner message, handoffs included (AD-9).
    max_steps_per_message: int = 12
    # AD-66: owner messages answered at the same time. More wait their turn, so a burst of messages can't use up
    # the database connections that page loads need. Keep it below db_pool_size.
    chat_workers: int = Field(default=8, ge=1, le=64)
    # AD-66: database connections kept open, and how many more may open under load.
    db_pool_size: int = Field(default=15, ge=1, le=200)
    db_max_overflow: int = Field(default=15, ge=0, le=200)
    # Starting values for the owner's settings; the settings API overrides them (AD-94).
    daily_spend_cap_usd: float | None = 5.0
    owner_timezone: str = "UTC"
    # AD-31: hosts a flow webhook may live on, e.g. ["n8n.example.com"]. Empty means no flow can be called.
    flow_allowed_hosts: list[str] = []
    # AD-32: sent as a header on every webhook call so the flow can refuse callers without it.
    flow_secret: SecretStr | None = None
    # AD-30: how long to wait for a flow's result before giving up.
    flow_timeout_seconds: float = 60.0
    # AD-35: nightly SQLite backup to a local folder.
    backup_enabled: bool = True
    backup_dir: str = "./backups"
    backup_hour: int = Field(default=2, ge=0, le=23)  # owner's local time
    backup_keep: int = Field(default=14, ge=1, le=365)
    # AD-148: on a hosted server, the host's scheduled job (cron) calls POST /api/backups/scheduled with
    # "Authorization: Bearer <this secret>" instead of AgentDesk timing backups itself. Setting it turns off
    # the in-process nightly job, which never fires on a host that sleeps or restarts.
    backup_cron_secret: SecretStr | None = None
    # AD-149: on Postgres, backups are pg_dump files in an S3-compatible bucket (S3, R2, B2...). The endpoint is
    # for anything but Amazon S3, e.g. https://<account>.r2.cloudflarestorage.com. Empty keys use the host's own
    # credentials (an IAM role). AGENTDESK_BACKUP_KEEP sets how many daily dumps are kept.
    backup_s3_bucket: str = ""
    backup_s3_prefix: str = "agentdesk-backups"
    backup_s3_endpoint_url: str = ""
    backup_s3_region: str = ""
    backup_s3_access_key_id: str = ""
    backup_s3_secret_access_key: SecretStr | None = None
    # AD-37: who may make an account after the first one. "invite" needs a valid invite to their email;
    # "open" lets anyone sign up and get a workspace of their own.
    signup: Literal["invite", "open"] = "invite"

    # AD-57: the address people and Slack reach this AgentDesk at, e.g. https://desk.example.com or a tunnel.
    # Slack's OAuth redirect, events and button presses all come back to it. Empty keeps the install local only.
    public_url: str = ""
    # AD-57: from the Slack app's Basic Information page. All three are needed before Slack can be connected.
    slack_client_id: str = ""
    slack_client_secret: SecretStr | None = None
    slack_signing_secret: SecretStr | None = None
    # AD-61: how often new approvals and finished workflow runs are posted to Slack. 0 turns the loop off.
    slack_notify_seconds: float = 3.0
    # AD-156: a Discord bot, from the Discord developer portal (General Information and Bot pages). Discord calls
    # the interactions endpoint at public_url, so public_url is needed too. The bot token never leaves the server.
    discord_application_id: str = ""
    discord_public_key: str = ""
    discord_bot_token: SecretStr | None = None

    # AD-147: true on a hosted server (the Docker image sets it). Every request then arrived over https through the
    # host's proxy, so cookies are always Secure. `python -m app.hosted` refuses to start without the settings below.
    hosted: bool = False
    # AD-147: Host names allowed besides localhost and public_url, e.g. the backend's own onrender.com address.
    allowed_hosts: list[str] = []
    # AD-147: Render sets this to the service's onrender.com address; it's allowed too, for Render's health checks.
    render_external_hostname: str = Field(default="", validation_alias="RENDER_EXTERNAL_HOSTNAME")
    # AD-147: the secret the Vercel frontend adds to every request it forwards (header x-agentdesk-proxy). With it set,
    # the backend answers only requests that came through Vercel, and trusts Vercel's x-real-ip for the visitor's IP.
    proxy_secret: SecretStr | None = None

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        """AD-147: hosts hand out postgres:// or postgresql:// addresses; AgentDesk talks to Postgres with psycopg 3."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url


def check_required_secrets(settings: Settings) -> None:
    missing = [env for field, env in REQUIRED_SECRETS.items() if not _value(getattr(settings, field))]
    if missing:
        raise MissingSecretError(
            "AgentDesk cannot start: set " + ", ".join(missing) + " in the environment or in backend/.env. "
            "See backend/.env.example for how to generate them."
        )
    if 0 < len(proxy_secret(settings)) < 32:  # AD-147: anyone who guesses it can skip the Vercel proxy
        raise MissingSecretError(
            "AgentDesk cannot start: AGENTDESK_PROXY_SECRET must be at least 32 characters. "
            "See backend/.env.example for how to generate one."
        )
    if 0 < len(backup_cron_secret(settings)) < 32:  # AD-148: anyone who guesses it can start backups
        raise MissingSecretError(
            "AgentDesk cannot start: AGENTDESK_BACKUP_CRON_SECRET must be at least 32 characters. "
            "See backend/.env.example for how to generate one."
        )


def served_over_https(settings: Settings, host: str | None) -> bool:
    """AD-66: whether this request came in through the https public address.

    Those get Secure cookies and HSTS. The same server reached at localhost (a laptop with a tunnel for Slack)
    is plain http, where Secure cookies would never come back.
    """
    if settings.hosted:  # AD-147: the host's proxy ends https, so every request reached it over https
        return True
    url = settings.public_url.strip()
    if not url.lower().startswith("https://"):
        return False
    return bool(host) and (urlsplit(url).hostname or "").lower() == host.lower()


def proxy_secret(settings: Settings) -> str:
    """AD-147: the secret the Vercel frontend sends with each request it forwards, or "" when there is none."""
    return _value(settings.proxy_secret)


def extra_hosts(settings: Settings) -> list[str]:
    """AD-147: Host names allowed besides localhost and the public address."""
    hosts = [h.strip().lower() for h in settings.allowed_hosts if h.strip()]
    if settings.render_external_hostname.strip():
        hosts.append(settings.render_external_hostname.strip().lower())
    return hosts


def backup_cron_secret(settings: Settings) -> str:
    """AD-148: the secret the host's scheduled job sends, or "" when scheduled backups are off."""
    return _value(settings.backup_cron_secret)


def slack_configured(settings: Settings) -> bool:
    """AD-57: Slack can be connected only once the server has the app's credentials and a public address."""
    return bool(
        settings.public_url.strip() and settings.slack_client_id.strip()
        and _value(settings.slack_client_secret) and _value(settings.slack_signing_secret)
    )


def discord_configured(settings: Settings) -> bool:
    """AD-156: Discord can be connected only once the server has the bot's details and a public address."""
    return bool(
        settings.public_url.strip() and settings.discord_application_id.strip()
        and settings.discord_public_key.strip() and _value(settings.discord_bot_token)
    )


def _value(secret: SecretStr | None) -> str:
    return secret.get_secret_value().strip() if secret else ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
