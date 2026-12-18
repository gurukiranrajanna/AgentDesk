"""Postgres backups to object storage (AD-149).

A hosted AgentDesk has no lasting local disk, so on Postgres a backup is a `pg_dump` (custom format) uploaded to
an S3-compatible bucket: Amazon S3, Cloudflare R2, Backblaze B2 or the host's own. One object per day, named for
the owner's local date; the oldest beyond AGENTDESK_BACKUP_KEEP are deleted. `restore` downloads one and loads it
with `pg_restore`, which is how a restore is checked (see `python -m app.restore_backup`). Restore into a server
at least as new as the pg_dump that made the backup: a newer dump carries settings an older server rejects.

Credentials come from the AGENTDESK_BACKUP_S3_ settings, or from the host's own credentials (an IAM role) when
those are empty. The database password reaches pg_dump through the environment, never its command line.
"""
import logging
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.engine import make_url

from app.backup import BackupUnavailable
from app.config import Settings

log = logging.getLogger("agentdesk.backup")
NAME = re.compile(r"^agentdesk-(\d{4}-\d{2}-\d{2})\.dump$")
DUMP_TIMEOUT_SECONDS = 30 * 60


@dataclass(frozen=True)
class StoredBackup:
    name: str
    day: str
    size_bytes: int


def is_postgres(database_url: str) -> bool:
    return make_url(database_url).get_backend_name() == "postgresql"


def storage_configured(settings: Settings) -> bool:
    return bool(settings.backup_s3_bucket.strip())


def _client(settings: Settings):
    import boto3  # only a hosted install with a bucket needs it loaded

    secret = settings.backup_s3_secret_access_key
    return boto3.client(
        "s3",
        endpoint_url=settings.backup_s3_endpoint_url.strip() or None,
        region_name=settings.backup_s3_region.strip() or None,
        aws_access_key_id=settings.backup_s3_access_key_id.strip() or None,
        aws_secret_access_key=secret.get_secret_value().strip() or None if secret else None,
    )


class ObjectStore:
    """The backups under one prefix of one bucket."""

    def __init__(self, settings: Settings, client=None):
        self.bucket = settings.backup_s3_bucket.strip()
        prefix = settings.backup_s3_prefix.strip().strip("/")
        self.prefix = f"{prefix}/" if prefix else ""
        self.client = client if client is not None else _client(settings)

    def _key(self, name: str) -> str:
        return self.prefix + name

    def list(self) -> list[StoredBackup]:
        found, token = [], None
        while True:
            page = self.client.list_objects_v2(
                Bucket=self.bucket, Prefix=self.prefix, **({"ContinuationToken": token} if token else {})
            )
            for item in page.get("Contents", []):
                name = item["Key"][len(self.prefix):]
                if m := NAME.match(name):
                    found.append(StoredBackup(name, m.group(1), int(item.get("Size", 0))))
            if not page.get("IsTruncated"):
                break
            token = page.get("NextContinuationToken")
        return sorted(found, key=lambda b: b.day, reverse=True)

    def put(self, path: Path, name: str) -> None:
        self.client.upload_file(str(path), self.bucket, self._key(name))

    def get(self, name: str, path: Path) -> None:
        self.client.download_file(self.bucket, self._key(name), str(path))

    def delete(self, name: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._key(name))


def libpq_env(database_url: str) -> dict[str, str]:
    """The connection as libpq environment variables, so the password never shows in a process list."""
    url = make_url(database_url)
    env = {"PGDATABASE": url.database or "postgres"}
    host = url.host or url.query.get("host")
    if isinstance(host, tuple):
        host = host[0]
    for var, value in (("PGHOST", host), ("PGPORT", url.port or url.query.get("port")), ("PGUSER", url.username),
                       ("PGPASSWORD", url.password)):
        if value:
            env[var] = str(value[0] if isinstance(value, tuple) else value)
    if sslmode := url.query.get("sslmode"):
        env["PGSSLMODE"] = str(sslmode)
    return env


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise BackupUnavailable(f"{name} isn't installed on this server. Install the PostgreSQL client tools.")
    return path


def _run(args: list[str], database_url: str, what: str) -> None:
    try:
        done = subprocess.run(args, env={**os.environ, **libpq_env(database_url)}, capture_output=True, text=True,
                              timeout=DUMP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise BackupUnavailable(f"{what} took too long and was stopped.") from exc
    if done.returncode != 0:
        log.warning("%s failed: %s", what, done.stderr.strip()[-2000:])
        if "unrecognized configuration parameter" in done.stderr:
            # A dump from a newer pg_dump carries settings an older server doesn't know.
            raise BackupUnavailable(f"{what} failed: the backup was made with newer PostgreSQL tools than this "
                                    "database server. Restore into a server at least as new as the pg_dump "
                                    "that made it.")
        raise BackupUnavailable(f"{what} failed. The server log has the details.")


def dump(database_url: str, target: Path) -> None:
    _run([_tool("pg_dump"), "--format=custom", "--no-owner", "--no-privileges", "--file", str(target)],
         database_url, "pg_dump")


def backup_to_store(settings: Settings, day: str, store: ObjectStore | None = None) -> StoredBackup:
    """Dump the database, upload it as the day's backup (replacing an earlier one that day) and prune old ones."""
    store = store or ObjectStore(settings)
    name = f"agentdesk-{day}.dump"
    with tempfile.TemporaryDirectory(prefix="agentdesk-backup-") as tmp:
        path = Path(tmp) / name
        dump(settings.database_url, path)
        size = path.stat().st_size
        _storage("Uploading the backup", lambda: store.put(path, name))
    for old in _storage("Listing backups", store.list)[max(settings.backup_keep, 1):]:
        _storage("Deleting an old backup", lambda old=old: store.delete(old.name))
    return StoredBackup(name, day, size)


def list_stored(settings: Settings, store: ObjectStore | None = None) -> list[StoredBackup]:
    return _storage("Listing backups", (store or ObjectStore(settings)).list)


def restore(settings: Settings, name: str, target_url: str, store: ObjectStore | None = None) -> None:
    """Load a stored backup into the database at target_url, replacing what's there."""
    if not NAME.match(name):
        raise BackupUnavailable(f"{name} isn't an AgentDesk backup name.")
    store = store or ObjectStore(settings)
    with tempfile.TemporaryDirectory(prefix="agentdesk-restore-") as tmp:
        path = Path(tmp) / name
        _storage("Downloading the backup", lambda: store.get(name, path))
        _run([_tool("pg_restore"), "--clean", "--if-exists", "--no-owner", "--no-privileges", "--exit-on-error",
              "--single-transaction", "--dbname", libpq_env(target_url)["PGDATABASE"], str(path)],
             target_url, "pg_restore")


def _storage(what: str, step):
    """Run a bucket step, turning the storage library's errors into one plain message without credentials."""
    try:
        return step()
    except BackupUnavailable:
        raise
    except Exception as exc:  # botocore's errors, and OSError from the file
        code = getattr(exc, "response", {}).get("Error", {}).get("Code") if hasattr(exc, "response") else None
        log.warning("%s failed: %s", what, type(exc).__name__ + (f" {code}" if code else ""))
        detail = f" ({code})" if code else ""
        raise BackupUnavailable(f"{what} failed{detail}. Check the AGENTDESK_BACKUP_S3_ settings.") from exc
