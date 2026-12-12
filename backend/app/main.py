"""FastAPI application factory."""
from fastapi import FastAPI

from app.chat.events import StreamHub
from app.config import Settings, check_required_secrets, get_settings
from app import csrf, errors, headers, security_net
from app.crypto import KeyCipher
from app.db import Database
from app.ratelimit import LoginLimiter
from app.redact import install_logging_filter
from app.runners.factory import make_runner_factory
from app.routes import agents, approvals, artifacts, auth, flows, health, keys, memory, messages, projects, runs, settings as settings_routes, tasks


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    check_required_secrets(settings)  # AD-77: refuse to start without secrets
    install_logging_filter()  # AD-83
    app = FastAPI(title="AgentDesk", version="0.1.0")
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    app.state.cipher = KeyCipher(settings.master_key.get_secret_value())
    app.state.login_limiter = LoginLimiter()
    app.state.runner_factory = make_runner_factory(settings)  # AD-17/AD-18
    app.state.streams = StreamHub()  # AD-91
    app.state.flow_transport = None  # AD-30: tests swap in a fake n8n
    security_net.install(app, settings.cors_origins)
    errors.install(app)
    csrf.install(app)
    headers.install(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(projects.router)
    app.include_router(agents.router)
    app.include_router(keys.router)
    app.include_router(messages.router)
    app.include_router(runs.router)
    app.include_router(settings_routes.router)
    app.include_router(memory.router)
    app.include_router(tasks.router)
    app.include_router(artifacts.router)
    app.include_router(approvals.router)
    app.include_router(flows.router)
    return app
