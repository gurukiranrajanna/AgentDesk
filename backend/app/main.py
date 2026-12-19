"""FastAPI application factory."""
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app import audit, csrf, errors, headers, owner_settings, security_net, tenancy
from app.backup import NightlyBackup
from app.chat.events import StreamHub
from app.config import (
    Settings,
    backup_cron_secret,
    check_required_secrets,
    extra_hosts,
    get_settings,
    proxy_secret,
    slack_configured,
)
from app.crypto import KeyCipher
from app.db import Database
from app.discord import sync as discord_sync
from app.ratelimit import LoginLimiter
from app.redact import install_logging_filter
from app.routes import (
    agents,
    approvals,
    artifacts,
    auth,
    backups,
    directory,
    discord,
    flows,
    health,
    keys,
    memory,
    messages,
    projects,
    runs,
    slack,
    summary,
    summons,
    tasks,
    workflow_runs,
    workflows,
    workspaces,
)
from app.routes import settings as settings_routes
from app.runners.factory import make_runner_factory
from app.slack import sync as slack_sync
from app.slack.events import SeenEvents
from app.slack.notify import SlackNotifier


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    check_required_secrets(settings)  # AD-77: refuse to start without secrets
    install_logging_filter()  # AD-83
    audit.install()  # AD-74: every change goes to the audit log
    tenancy.install()  # AD-38: a signed-in session only sees its own workspace
    slack_sync.install()  # AD-58: replies to a Slack thread's message join that thread
    discord_sync.install()  # AD-157: replies to a Discord message go back to Discord
    app = FastAPI(title="AgentDesk", version="0.1.0", lifespan=_lifespan)
    app.state.settings = settings
    app.state.db = Database(settings.database_url, settings.db_pool_size, settings.db_max_overflow)
    app.state.chat_slots = threading.BoundedSemaphore(settings.chat_workers)  # AD-66
    app.state.chat_limiter = None  # AD-66: made on first use, inside the event loop
    app.state.cipher = KeyCipher(settings.master_key.get_secret_value())
    app.state.login_limiter = LoginLimiter()
    app.state.runner_factory = make_runner_factory(settings)  # AD-17/AD-18
    app.state.streams = StreamHub()  # AD-91
    app.state.flow_transport = None  # AD-30: tests swap in a fake n8n
    app.state.slack_transport = None  # AD-57: tests swap in a fake Slack
    app.state.discord_transport = None  # AD-156: tests swap in a fake Discord
    app.state.slack_seen = SeenEvents()  # AD-58: an event Slack sends twice is handled once
    security_net.install(app, settings.cors_origins, settings.public_url, extra_hosts(settings))
    if proxy_secret(settings):  # AD-147: a hosted backend answers only through the Vercel frontend
        security_net.install_proxy_guard(app, proxy_secret(settings))
    errors.install(app)
    csrf.install(app)
    headers.install(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(projects.router)
    app.include_router(agents.router)
    app.include_router(directory.router)
    app.include_router(keys.router)
    app.include_router(messages.router)
    app.include_router(runs.router)
    app.include_router(settings_routes.router)
    app.include_router(memory.router)
    app.include_router(tasks.router)
    app.include_router(artifacts.router)
    app.include_router(approvals.router)
    app.include_router(flows.router)
    app.include_router(backups.router)
    app.include_router(backups.scheduled_router)
    app.include_router(summary.router)
    app.include_router(summons.router)
    app.include_router(workspaces.router)
    app.include_router(workflow_runs.router)
    app.include_router(workflows.router)
    app.include_router(slack.router)
    app.include_router(discord.router)
    return app


def _owner_timezone(app: FastAPI) -> str:
    with app.state.db.SessionLocal() as db:
        return owner_settings.load(db, app.state.settings).timezone


@asynccontextmanager
async def _lifespan(app: FastAPI):
    settings = app.state.settings
    nightly = None
    # AD-35; AD-148: with a cron secret, the host's scheduled job takes the backups instead.
    if settings.backup_enabled and settings.database_url.startswith("sqlite") and not backup_cron_secret(settings):
        nightly = NightlyBackup(
            settings.database_url, Path(settings.backup_dir), settings.backup_keep, settings.backup_hour,
            timezone_of=lambda: _owner_timezone(app),
        )
        nightly.start()
    notifier = None
    if settings.slack_notify_seconds > 0 and slack_configured(settings):  # AD-61
        notifier = SlackNotifier(app.state, settings.slack_notify_seconds)
        notifier.start()
    try:
        yield
    finally:
        if nightly is not None:
            nightly.stop()
        if notifier is not None:
            notifier.stop()
