"""AD-40: AgentDesk runs on Postgres, and a V1 SQLite database copies into it with the same data.

The whole suite runs on Postgres when AGENTDESK_TEST_POSTGRES_URL is set (see conftest.py). The copy test
always runs: into Postgres when it's set, otherwise into a second SQLite file.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import Base, make_engine
from app.dbcopy import CopyError, copy_database, main
from app.migrations import upgrade_to_head
from tests.chat_helpers import post, setup_team
from tests.conftest import OWNER, TEST_MASTER_KEY, TEST_POSTGRES_URL, TEST_SESSION_SECRET

pg_only = pytest.mark.skipif(not TEST_POSTGRES_URL, reason="set AGENTDESK_TEST_POSTGRES_URL to run on Postgres")


def _client(url: str, folder: Path) -> TestClient:
    from app.config import Settings
    from app.main import create_app

    settings = Settings(
        database_url=url, master_key=TEST_MASTER_KEY, session_secret=TEST_SESSION_SECRET, runner="stub",
        backup_enabled=False, backup_dir=str(folder / "backups"),
    )
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8000")


def _fill(client: TestClient) -> int:
    """A V1 database with a bit of everything, including both foreign-key cycles."""
    r = client.post("/api/auth/setup", json=OWNER)
    assert r.status_code == 201, r.text
    client.headers["X-CSRF-Token"] = client.cookies.get("agentdesk_csrf")
    pid = setup_team(client)
    stub = client.app.state.runner_factory("unused")
    post(client, pid, "@ceo plan the launch")
    stub.script("Ready.\nApproval needed: publish the pricing page")  # message -> approval -> run -> message
    post(client, pid, "@ceo get pricing live")
    art = client.post(f"/api/projects/{pid}/artifacts", json={"title": "Spec", "content": "v1"}).json()
    client.post(f"/api/projects/{pid}/artifacts/{art['id']}/versions", json={"content": "v2"})  # artifact <-> version
    client.post(f"/api/projects/{pid}/tasks", json={"title": "Write the spec"})
    return pid


def _dump(url: str) -> dict[str, list[tuple]]:
    engine = make_engine(url)
    with engine.connect() as conn:
        out = {}
        for t in Base.metadata.sorted_tables:
            pk = list(t.primary_key.columns)
            out[t.name] = [tuple(r) for r in conn.execute(select(t).order_by(*pk))]
    engine.dispose()
    return out


@pytest.fixture
def source(tmp_path):
    url = f"sqlite:///{tmp_path / 'v1.db'}"
    upgrade_to_head(url)
    with _client(url, tmp_path) as c:
        _fill(c)
    return url


def test_copy_keeps_every_row_the_same(source, db_url, tmp_path):
    # db_url is an empty, migrated database: Postgres when the suite runs on Postgres.
    report = copy_database(make_engine(source), make_engine(db_url))
    before, after = _dump(source), _dump(db_url)
    assert report.rows == {name: len(rows) for name, rows in before.items()}
    assert report.rows["messages"] > 0 and report.rows["approvals"] == 1 and report.rows["artifact_versions"] == 2
    assert after == before


def test_copied_database_keeps_working(source, db_url, tmp_path):
    copy_database(make_engine(source), make_engine(db_url))
    with _client(db_url, tmp_path) as c:
        r = c.post("/api/auth/login", json=OWNER)
        assert r.status_code == 200, r.text
        c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
        # New rows get fresh ids after the copied ones (Postgres id counters were moved on).
        old_ids = [p["id"] for p in c.get("/api/projects").json()]
        new = c.post("/api/projects", json={"name": "After the move"})
        assert new.status_code == 201, new.text
        assert new.json()["id"] > max(old_ids)
        assert post(c, new.json()["id"], "hello")["content"] == "hello"


def test_copy_refuses_a_target_that_has_data(source, db_url):
    copy_database(make_engine(source), make_engine(db_url))
    with pytest.raises(CopyError, match="already has rows"):
        copy_database(make_engine(source), make_engine(db_url))


def test_copy_refuses_a_source_without_migrations(tmp_path, db_url):
    blank = f"sqlite:///{tmp_path / 'blank.db'}"
    make_engine(blank).connect().close()
    with pytest.raises(CopyError, match="no migration history"):
        copy_database(make_engine(blank), make_engine(db_url))


def test_command_line_prints_the_counts(source, db_url, capsys):
    assert main(["--source", source, "--target", db_url]) == 0
    assert "Copied" in capsys.readouterr().out
    assert main(["--source", source, "--target", db_url]) == 1
    assert "Nothing copied" in capsys.readouterr().err


@pg_only
def test_suite_database_is_postgres(db_url):
    assert make_engine(db_url).dialect.name == "postgresql"


@pg_only
def test_backups_on_postgres_say_they_need_a_bucket(owner_client):
    r = owner_client.post("/api/backups")
    assert r.status_code == 409
    assert "AGENTDESK_BACKUP_S3_BUCKET" in r.json()["error"]["message"]  # AD-149
