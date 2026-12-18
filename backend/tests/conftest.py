import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.migrations import upgrade_to_head

# AD-40: set this to a Postgres server URL to run the whole suite on Postgres instead of SQLite,
# e.g. postgresql+psycopg://postgres:postgres@localhost:5432/postgres. The user must be allowed to create databases.
TEST_POSTGRES_URL = os.environ.get("AGENTDESK_TEST_POSTGRES_URL", "").strip()
TEMPLATE_DB = "agentdesk_test_template"


def _admin_engine():
    return create_engine(TEST_POSTGRES_URL, isolation_level="AUTOCOMMIT")


def _pg_url(database: str) -> str:
    return make_url(TEST_POSTGRES_URL).set(database=database).render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def pg_template():
    """On Postgres, migrate one template database per run; each test then gets a fast copy of it."""
    if not TEST_POSTGRES_URL:
        yield None
        return
    engine = _admin_engine()
    with engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEMPLATE_DB}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{TEMPLATE_DB}"'))
    upgrade_to_head(_pg_url(TEMPLATE_DB))
    yield TEMPLATE_DB
    with engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEMPLATE_DB}" WITH (FORCE)'))
    engine.dispose()


@pytest.fixture
def db_url(tmp_path, pg_template):
    if pg_template is None:
        url = f"sqlite:///{tmp_path / 'test.db'}"
        upgrade_to_head(url)
        yield url
        return
    name = f"agentdesk_test_{uuid.uuid4().hex[:12]}"
    engine = _admin_engine()
    with engine.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}" TEMPLATE "{pg_template}"'))
    yield _pg_url(name)
    with engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    engine.dispose()


@pytest.fixture
def session(db_url):
    from app.db import Database

    db = Database(db_url)
    with db.SessionLocal() as s:
        yield s


TEST_MASTER_KEY = "YWdlbnRkZXNrLXRlc3QtbWFzdGVyLWtleS0zMmJ5dGU="  # test only
TEST_SESSION_SECRET = "test-session-secret-not-for-real-use"


@pytest.fixture
def settings(db_url, tmp_path):
    from app.config import Settings

    # The stub runner keeps the whole suite offline (AD-18).
    return Settings(
        database_url=db_url, master_key=TEST_MASTER_KEY, session_secret=TEST_SESSION_SECRET, runner="stub",
        backup_enabled=False, backup_dir=str(tmp_path / "backups"),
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
