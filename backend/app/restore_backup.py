"""AD-149: list the Postgres backups in the bucket, or load one into a database.

    python -m app.restore_backup --list
    python -m app.restore_backup agentdesk-2026-12-18.dump --into postgresql+psycopg://... --yes

Restoring replaces what is in the target database, so it asks for --yes. Point --into at a new,
empty database first to check a backup, then at the real one once you're sure.
"""
import argparse
import sys

from app import backup_store
from app.backup import BackupUnavailable
from app.config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="List AgentDesk backups in the bucket, or restore one.")
    parser.add_argument("name", nargs="?", help="backup to restore, e.g. agentdesk-2026-12-18.dump")
    parser.add_argument("--list", action="store_true", help="list the backups in the bucket")
    parser.add_argument("--into", help="Postgres URL to restore into (its tables are replaced)")
    parser.add_argument("--yes", action="store_true", help="confirm replacing the target database's tables")
    args = parser.parse_args(argv)
    settings = get_settings()
    if not backup_store.storage_configured(settings):
        print("Set AGENTDESK_BACKUP_S3_BUCKET and the other AGENTDESK_BACKUP_S3_ settings first.", file=sys.stderr)
        return 2
    try:
        if args.list or not args.name:
            for b in backup_store.list_stored(settings):
                print(f"{b.name}  {b.size_bytes} bytes")
            return 0
        if not args.into:
            print("Say which database to restore into with --into.", file=sys.stderr)
            return 2
        if not args.yes:
            print("Restoring replaces the tables in that database. Run again with --yes to go ahead.", file=sys.stderr)
            return 2
        backup_store.restore(settings, args.name, args.into)
    except BackupUnavailable as exc:
        print(f"Nothing restored: {exc}", file=sys.stderr)
        return 1
    print(f"Restored {args.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
