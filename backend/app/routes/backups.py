"""Backups (AD-35): list the nightly backups and take one now. AD-148: a scheduled job can take one too."""
import hmac
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import backup_store, owner_settings
from app.backup import BackupUnavailable, backup_now, list_backups, local_day
from app.config import Settings, backup_cron_secret
from app.deps import get_db
from app.errors import ApiError
from app.permissions import require_install_admin
from app.schemas import BackupOut

router = APIRouter(prefix="/api/backups", tags=["backups"], dependencies=[Depends(require_install_admin)])
# The scheduled job has no session: it proves itself with the shared secret instead.
scheduled_router = APIRouter(prefix="/api/backups", tags=["backups"])


def _out(b) -> BackupOut:
    return BackupOut(name=b.name, day=b.day, size_bytes=b.size_bytes)


@router.get("", response_model=list[BackupOut])
def read_backups(request: Request):
    """Backups in the folder, or in the bucket on Postgres (AD-149), newest first."""
    settings = request.app.state.settings
    if _to_bucket(settings):
        try:
            return [_out(b) for b in backup_store.list_stored(settings)]
        except BackupUnavailable as exc:
            raise ApiError(409, "conflict", str(exc)) from exc
    return [_out(b) for b in list_backups(Path(settings.backup_dir))]


def _to_bucket(settings: Settings) -> bool:
    return backup_store.is_postgres(settings.database_url) and backup_store.storage_configured(settings)


def _backup(settings: Settings, db: Session) -> BackupOut:
    tz = owner_settings.load(db, settings).timezone
    try:
        if _to_bucket(settings):
            return _out(backup_store.backup_to_store(settings, local_day(tz)))
        if backup_store.is_postgres(settings.database_url):
            raise BackupUnavailable("Backups on Postgres go to a bucket. Set AGENTDESK_BACKUP_S3_BUCKET and the other "
                                    "AGENTDESK_BACKUP_S3_ settings.")
        made = backup_now(settings.database_url, Path(settings.backup_dir), local_day(tz), settings.backup_keep)
    except BackupUnavailable as exc:
        raise ApiError(409, "conflict", str(exc)) from exc
    return _out(made)


@router.post("", response_model=BackupOut, status_code=201)
def take_backup(request: Request, db: Session = Depends(get_db)):
    """Back up now. Today's file is replaced if there is one."""
    return _backup(request.app.state.settings, db)


@scheduled_router.post("/scheduled", response_model=BackupOut, status_code=201)
def scheduled_backup(request: Request, db: Session = Depends(get_db)):
    """AD-148: the host's scheduled job takes the day's backup, with "Authorization: Bearer <secret>"."""
    settings = request.app.state.settings
    secret = backup_cron_secret(settings)
    if not secret:
        raise ApiError(404, "not_found", "Scheduled backups aren't turned on. Set AGENTDESK_BACKUP_CRON_SECRET.")
    scheme, _, sent = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(sent.strip().encode(), secret.encode()):
        raise ApiError(401, "unauthorized", "This request doesn't carry the scheduled backup secret.")
    return _backup(settings, db)
