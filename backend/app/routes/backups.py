"""Backups (AD-35): list the nightly backups and take one now."""
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import owner_settings
from app.auth import require_owner
from app.backup import BackupUnavailable, backup_now, list_backups, local_day
from app.deps import get_db
from app.errors import ApiError
from app.permissions import require
from app.schemas import BackupOut

router = APIRouter(prefix="/api/backups", tags=["backups"], dependencies=[Depends(require_owner), Depends(require("run_backups"))])


def _out(b) -> BackupOut:
    return BackupOut(name=b.name, day=b.day, size_bytes=b.size_bytes)


@router.get("", response_model=list[BackupOut])
def read_backups(request: Request):
    """Backups in the folder, newest first."""
    return [_out(b) for b in list_backups(Path(request.app.state.settings.backup_dir))]


@router.post("", response_model=BackupOut, status_code=201)
def take_backup(request: Request, db: Session = Depends(get_db)):
    """Back up now. Today's file is replaced if there is one."""
    settings = request.app.state.settings
    tz = owner_settings.load(db, settings).timezone
    try:
        made = backup_now(settings.database_url, Path(settings.backup_dir), local_day(tz), settings.backup_keep)
    except BackupUnavailable as exc:
        raise ApiError(409, "conflict", str(exc)) from exc
    return _out(made)
