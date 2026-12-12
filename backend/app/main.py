"""FastAPI application factory."""
from fastapi import FastAPI

from app.config import Settings, check_required_secrets, get_settings
from app.db import Database


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    check_required_secrets(settings)  # AD-77: refuse to start without secrets
    app = FastAPI(title="AgentDesk", version="0.1.0")
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    return app
