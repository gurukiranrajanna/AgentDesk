from pathlib import Path

import pytest

from app.migrations import upgrade_to_head


@pytest.fixture
def db_url(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    upgrade_to_head(url)
    return url


@pytest.fixture
def session(db_url):
    from app.db import Database

    db = Database(db_url)
    with db.SessionLocal() as s:
        yield s


TEST_MASTER_KEY = "YWdlbnRkZXNrLXRlc3QtbWFzdGVyLWtleS0zMmJ5dGU="  # test only
TEST_SESSION_SECRET = "test-session-secret-not-for-real-use"


@pytest.fixture
def settings(db_url):
    from app.config import Settings

    # The stub runner keeps the whole suite offline (AD-18).
    return Settings(
        database_url=db_url, master_key=TEST_MASTER_KEY, session_secret=TEST_SESSION_SECRET, runner="stub",
        backup_enabled=False, backup_dir=str(Path(db_url.removeprefix("sqlite:///")).parent / "backups"),
    )


@pytest.fixture
def app(settings):
    from app.main import create_app

    return create_app(settings)


@pytest.fixture
def client(app):
    from fastapi.testclient import TestClient

    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


OWNER = {"email": "owner@example.com", "password": "correct horse battery"}


@pytest.fixture
def owner_client(client):
    """A client signed in as the owner."""
    r = client.post("/api/auth/setup", json=OWNER)
    assert r.status_code == 201, r.text
    client.headers["X-CSRF-Token"] = client.cookies.get("agentdesk_csrf")
    return client


@pytest.fixture
def stub(app):
    """The stub runner the app uses, for scripting replies."""
    return app.state.runner_factory("unused")
