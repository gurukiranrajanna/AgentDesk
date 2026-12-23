"""Nightly SQLite backup to a local folder (AD-35).

The backup uses SQLite's online backup API, so it is consistent even while the app is writing.
One file per day, named for the owner's local date; the oldest files beyond the keep count are removed.
"""
import logging
import os
import re
import sqlite3
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy.engine import make_url

log = logging.getLogger("agentdesk.backup")
NAME = re.compile(r"^agentdesk-(\d{4}-\d{2}-\d{2})\.db$")
CHECK_EVERY_SECONDS = 15 * 60


class BackupUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class BackupFile:
    name: str
    day: str
    size_bytes: int
    path: Path


def sqlite_path(database_url: str) -> Path:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise BackupUnavailable("Backups work only with a SQLite database file.")
    return Path(url.database).resolve()


def list_backups(folder: Path) -> list[BackupFile]:
    if not folder.is_dir():
        return []
    found = [
        BackupFile(p.name, m.group(1), p.stat().st_size, p)
        for p in folder.iterdir()
        if p.is_file() and (m := NAME.match(p.name))
    ]
    return sorted(found, key=lambda b: b.day, reverse=True)


def local_day(tz: str, now: datetime | None = None) -> str:
    zone = _zone(tz)
    return (now or datetime.now(zone)).astimezone(zone).date().isoformat()


def backup_now(database_url: str, folder: Path, day: str, keep: int) -> BackupFile:
    """Write today's backup (replacing an earlier one from the same day) and prune old ones."""
    source = sqlite_path(database_url)
    if not source.exists():
        raise BackupUnavailable(f"The database file {source.name} doesn't exist yet.")
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)  # the database holds encrypted keys and chat history
    target = folder / f"agentdesk-{day}.db"
    partial = target.with_suffix(".db.partial")
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(partial)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    os.chmod(partial, 0o600)
    os.replace(partial, target)
    for old in list_backups(folder)[max(keep, 1):]:
        old.path.unlink(missing_ok=True)
    return next(b for b in list_backups(folder) if b.name == target.name)


def due(folder: Path, day: str, hour_now: int, backup_hour: int) -> bool:
    """A backup is due once a day, at or after the backup hour, if today's file isn't there yet."""
    return hour_now >= backup_hour and not (folder / f"agentdesk-{day}.db").exists()


class NightlyBackup:
    """Checks every few minutes and writes the day's backup once it is due (catches up after sleep)."""

    def __init__(self, database_url: str, folder: Path, keep: int, hour: int, timezone_of):
        self.database_url, self.folder, self.keep, self.hour = database_url, folder, keep, hour
        self.timezone_of = timezone_of  # callable returning the owner's time zone name
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self, now: datetime | None = None) -> BackupFile | None:
        tz = self.timezone_of()
        zone_now = (now or datetime.now(UTC)).astimezone(_zone(tz))
        day = zone_now.date().isoformat()
        if not due(self.folder, day, zone_now.hour, self.hour):
            return None
        try:
            made = backup_now(self.database_url, self.folder, day, self.keep)
        except (BackupUnavailable, OSError, sqlite3.Error) as exc:
            log.warning("Nightly backup failed: %s", exc)
            return None
        log.info("Nightly backup written: %s", made.name)
        return made

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="agentdesk-backup", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.tick()
            self._stop.wait(CHECK_EVERY_SECONDS)


def _zone(tz: str) -> tzinfo:
    # Falls back to the built-in UTC, which needs no time zone database (AD-152: Windows has none
    # unless the tzdata package is installed, and ZoneInfo("UTC") itself would fail there).
    try:
        return ZoneInfo(tz)
    except Exception:
        return UTC
