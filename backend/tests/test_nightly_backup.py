"""AD-35: a backup file of the SQLite database appears each night in a local folder."""
import sqlite3
import stat
import time
from datetime import UTC, datetime

import pytest

from app.backup import BackupUnavailable, NightlyBackup, backup_now, list_backups
from tests.conftest import TEST_POSTGRES_URL

# V1 backups copy the SQLite file; on Postgres the API says so instead (tests/test_postgres.py).
pytestmark = pytest.mark.skipif(bool(TEST_POSTGRES_URL), reason="SQLite backups only")


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "backups"


def nightly(db_url, folder, keep=3, hour=2, tz="Asia/Kolkata"):
    return NightlyBackup(db_url, folder, keep, hour, timezone_of=lambda: tz)


def test_backup_appears_after_the_backup_hour(db_url, folder):
    job = nightly(db_url, folder)
    # 20:00 UTC on Dec 11 is 01:30 on Dec 12 in Kolkata: not yet due.
    assert job.tick(datetime(2026, 12, 11, 20, 0, tzinfo=UTC)) is None
    made = job.tick(datetime(2026, 12, 11, 21, 0, tzinfo=UTC))  # 02:30 local
    assert made.name == "agentdesk-2026-12-12.db"


def test_one_backup_per_night(db_url, folder):
    job = nightly(db_url, folder)
    assert job.tick(datetime(2026, 12, 11, 21, 0, tzinfo=UTC)) is not None
    assert job.tick(datetime(2026, 12, 12, 5, 0, tzinfo=UTC)) is None  # same local day
    assert job.tick(datetime(2026, 12, 12, 21, 0, tzinfo=UTC)).day == "2026-12-13"


def test_catches_up_after_the_laptop_slept_through_the_hour(db_url, folder):
    job = nightly(db_url, folder)
    assert job.tick(datetime(2026, 12, 12, 9, 0, tzinfo=UTC)) is not None  # 14:30 local


def test_backup_is_a_readable_copy(db_url, folder):
    made = backup_now(db_url, folder, "2026-12-12", keep=3)
    con = sqlite3.connect(made.path)
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    con.close()
    assert {"projects", "messages", "runs", "flows"} <= tables


def test_backup_is_private_to_the_owner(db_url, folder):
    made = backup_now(db_url, folder, "2026-12-12", keep=3)
    assert stat.S_IMODE(made.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_old_backups_are_pruned(db_url, folder):
    for day in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"):
        backup_now(db_url, folder, day, keep=3)
    assert [b.day for b in list_backups(folder)] == ["2026-12-04", "2026-12-03", "2026-12-02"]


def test_other_files_in_the_folder_are_left_alone(db_url, folder):
    folder.mkdir()
    (folder / "notes.txt").write_text("mine")
    backup_now(db_url, folder, "2026-12-12", keep=1)
    assert (folder / "notes.txt").exists()


def test_only_sqlite_files_can_be_backed_up(folder):
    with pytest.raises(BackupUnavailable):
        backup_now("postgresql://u@localhost/agentdesk", folder, "2026-12-12", keep=3)


def test_a_failed_backup_is_logged_not_raised(folder, caplog, tmp_path):
    job = nightly(f"sqlite:///{tmp_path / 'missing.db'}", folder)
    assert job.tick(datetime(2026, 12, 11, 21, 0, tzinfo=UTC)) is None
    assert "Nightly backup failed" in caplog.text


def test_api_takes_and_lists_backups(owner_client):
    r = owner_client.post("/api/backups")
    assert r.status_code == 201, r.text
    listed = owner_client.get("/api/backups").json()
    assert [b["name"] for b in listed] == [r.json()["name"]] and listed[0]["size_bytes"] > 0


def test_api_needs_the_owner(client):
    assert client.get("/api/backups").status_code == 401


def test_server_starts_the_nightly_job(settings, folder):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(settings.model_copy(update={"backup_enabled": True, "backup_hour": 0, "backup_dir": str(folder)}))
    with TestClient(app, base_url="http://127.0.0.1:8000"):
        for _ in range(50):
            if list_backups(folder):
                break
            time.sleep(0.1)
    assert len(list_backups(folder)) == 1


def test_backup_runs_where_there_is_no_time_zone_database(db_url, folder, monkeypatch):
    # AD-152: Windows has no system time zone data, so every ZoneInfo lookup fails there
    # unless tzdata is installed. The nightly job must still run, in UTC, instead of crashing.
    from zoneinfo import ZoneInfoNotFoundError

    import app.backup as backup

    def no_database(key):
        raise ZoneInfoNotFoundError(f"No time zone found with key {key}")

    monkeypatch.setattr(backup, "ZoneInfo", no_database)
    made = nightly(db_url, folder, hour=2).tick(datetime(2026, 12, 21, 3, 0, tzinfo=UTC))
    assert made is not None and made.day == "2026-12-21"
    assert made.name == "agentdesk-2026-12-21.db"


def test_tzdata_is_a_dependency():
    # AD-152: zoneinfo needs the tzdata package on Windows.
    import tomllib
    from pathlib import Path

    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    assert any(dep.split(">")[0].split("=")[0].strip() == "tzdata" for dep in project["project"]["dependencies"])
