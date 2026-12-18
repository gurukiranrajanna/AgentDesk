"""AD-149: on Postgres, backups are pg_dump files in an S3-compatible bucket, kept for a set number of days."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from app import backup_store
from app.backup import BackupUnavailable
from app.models import Project
from tests.conftest import TEST_POSTGRES_URL, _admin_engine, _pg_url

pg_only = pytest.mark.skipif(not TEST_POSTGRES_URL, reason="needs Postgres")
has_pg_tools = pytest.mark.skipif(not (shutil.which("pg_dump") and shutil.which("pg_restore")),
                                  reason="needs pg_dump and pg_restore")


class FakeBucket:
    """The four S3 calls the store makes, kept in memory. Pages of two, to exercise continuation."""

    def __init__(self):
        self.objects: dict[tuple[str, str], bytes] = {}
        self.fail: Exception | None = None

    def _check(self):
        if self.fail:
            raise self.fail

    def upload_file(self, filename, bucket, key):
        self._check()
        self.objects[(bucket, key)] = Path(filename).read_bytes()

    def download_file(self, bucket, key, filename):
        self._check()
        Path(filename).write_bytes(self.objects[(bucket, key)])

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)

    def list_objects_v2(self, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(k for b, k in self.objects if b == Bucket and k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start:start + 2]
        more = start + 2 < len(keys)
        return {"Contents": [{"Key": k, "Size": len(self.objects[(Bucket, k)])} for k in page], "IsTruncated": more,
                **({"NextContinuationToken": str(start + 2)} if more else {})}


@pytest.fixture
def bucket():
    return FakeBucket()


@pytest.fixture
def settings(settings):
    return settings.model_copy(update={"backup_s3_bucket": "acme-backups", "backup_s3_prefix": "agentdesk/", "backup_keep": 3})


@pytest.fixture
def store(settings, bucket):
    return backup_store.ObjectStore(settings, client=bucket)


def fake_dump(monkeypatch, content=b"PGDMP fake dump"):
    monkeypatch.setattr(backup_store, "dump", lambda url, target: target.write_bytes(content))


def test_a_backup_is_uploaded_under_the_prefix_as_the_days_dump(settings, store, bucket, monkeypatch):
    fake_dump(monkeypatch)
    made = backup_store.backup_to_store(settings, "2026-12-18", store)
    assert made.name == "agentdesk-2026-12-18.dump" and made.size_bytes == len(b"PGDMP fake dump")
    assert bucket.objects == {("acme-backups", "agentdesk/agentdesk-2026-12-18.dump"): b"PGDMP fake dump"}


def test_only_the_newest_days_are_kept(settings, store, bucket, monkeypatch):
    fake_dump(monkeypatch)
    bucket.objects[("acme-backups", "agentdesk/notes.txt")] = b"left alone"
    for day in ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"):
        backup_store.backup_to_store(settings, day, store)
    assert [b.day for b in store.list()] == ["2026-12-18", "2026-12-17", "2026-12-16"]
    assert ("acme-backups", "agentdesk/notes.txt") in bucket.objects


def test_the_same_day_replaces_its_backup(settings, store, monkeypatch):
    fake_dump(monkeypatch, b"first")
    backup_store.backup_to_store(settings, "2026-12-18", store)
    fake_dump(monkeypatch, b"second, longer")
    backup_store.backup_to_store(settings, "2026-12-18", store)
    [only] = store.list()
    assert only.size_bytes == len(b"second, longer")


def test_a_bucket_error_is_one_plain_message(settings, store, bucket, monkeypatch):
    fake_dump(monkeypatch)

    class AccessDenied(Exception):
        def __init__(self):
            super().__init__("key AKIA123 is not allowed")
            self.response = {"Error": {"Code": "AccessDenied", "Message": "key AKIA123 is not allowed"}}

    bucket.fail = AccessDenied()
    with pytest.raises(BackupUnavailable) as raised:
        backup_store.backup_to_store(settings, "2026-12-18", store)
    assert str(raised.value) == "Uploading the backup failed (AccessDenied). Check the AGENTDESK_BACKUP_S3_ settings."


def test_the_password_goes_to_pg_dump_in_the_environment():
    env = backup_store.libpq_env("postgresql+psycopg://desk:s3cret@db.example.com:6543/agentdesk?sslmode=require")
    assert env == {"PGDATABASE": "agentdesk", "PGHOST": "db.example.com", "PGPORT": "6543", "PGUSER": "desk",
                   "PGPASSWORD": "s3cret", "PGSSLMODE": "require"}
    assert backup_store.libpq_env("postgresql+psycopg://postgres@/postgres?host=/tmp&port=5433")["PGHOST"] == "/tmp"


def test_the_bucket_client_uses_the_settings(settings):
    client = backup_store._client(settings.model_copy(update={
        "backup_s3_endpoint_url": "https://acct.r2.cloudflarestorage.com", "backup_s3_region": "auto",
        "backup_s3_access_key_id": "key-id", "backup_s3_secret_access_key": SecretStr("key-secret"),
    }))
    assert client.meta.endpoint_url == "https://acct.r2.cloudflarestorage.com" and client.meta.region_name == "auto"


def test_restore_refuses_a_name_that_isnt_a_backup(settings, store):
    with pytest.raises(BackupUnavailable):
        backup_store.restore(settings, "../../etc/passwd", "postgresql+psycopg://x@/y", store)


@pg_only
def test_the_api_backs_up_to_the_bucket_and_lists_it(owner_client, app, bucket, monkeypatch):
    fake_dump(monkeypatch)
    monkeypatch.setattr(backup_store, "_client", lambda settings: bucket)
    r = owner_client.post("/api/backups")
    assert r.status_code == 201, r.text
    assert [b["name"] for b in owner_client.get("/api/backups").json()] == [r.json()["name"]]


@pg_only
@has_pg_tools
def test_a_backup_restores_into_a_fresh_database(owner_client, app, settings, bucket, db_url, monkeypatch):
    """The real round trip: pg_dump, upload, download, pg_restore into an empty database, same rows."""
    tools = int(re.search(r"(\d+)", subprocess.run(["pg_dump", "--version"], capture_output=True, text=True).stdout)[1])
    with _admin_engine().connect() as conn:
        server = int(conn.scalar(text("SHOW server_version_num"))) // 10000
    if tools > server:
        pytest.skip(f"pg_dump {tools} makes dumps a Postgres {server} server can't load")
    monkeypatch.setattr(backup_store, "_client", lambda settings: bucket)
    owner_client.post("/api/projects", json={"name": "Launch"})
    assert owner_client.post("/api/backups").status_code == 201
    [made] = owner_client.get("/api/backups").json()

    fresh = make_url(db_url).database + "_restored"
    with _admin_engine().connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{fresh}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{fresh}"'))
    try:
        target = _pg_url(fresh)
        backup_store.restore(settings, made["name"], target, backup_store.ObjectStore(settings, client=bucket))
        engine = create_engine(target)
        with engine.connect() as conn:
            assert conn.scalars(select(Project.name)).all() == ["Launch"]
        engine.dispose()
    finally:
        with _admin_engine().connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{fresh}" WITH (FORCE)'))


def test_the_restore_command_asks_before_replacing(settings, bucket, monkeypatch, capsys):
    from app import restore_backup

    monkeypatch.setattr(restore_backup, "get_settings", lambda: settings)
    monkeypatch.setattr(backup_store, "_client", lambda s: bucket)
    called = []
    monkeypatch.setattr(backup_store, "restore", lambda *a: called.append(a))
    assert restore_backup.main(["agentdesk-2026-12-18.dump", "--into", "postgresql+psycopg://x@/y"]) == 2
    assert "--yes" in capsys.readouterr().err and not called
    assert restore_backup.main(["agentdesk-2026-12-18.dump", "--into", "postgresql+psycopg://x@/y", "--yes"]) == 0
    assert called and called[0][1:] == ("agentdesk-2026-12-18.dump", "postgresql+psycopg://x@/y")


def test_a_restore_into_an_older_server_says_why(monkeypatch, tmp_path):
    """pg_dump 17 writes settings that a Postgres 16 server rejects; the message names the version gap."""
    monkeypatch.setattr(backup_store, "_tool", lambda name: name)
    failed = subprocess.CompletedProcess([], 1, "", 'ERROR:  unrecognized configuration parameter "transaction_timeout"')
    monkeypatch.setattr(backup_store.subprocess, "run", lambda *a, **k: failed)
    with pytest.raises(BackupUnavailable, match="newer PostgreSQL tools"):
        backup_store._run(["pg_restore"], "postgresql+psycopg://x@/y", "pg_restore")
