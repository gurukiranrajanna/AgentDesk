"""Read and change the owner's settings: daily spend cap and time zone (AD-94)."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app import owner_settings
from app.auth import require_owner
from app.deps import get_db
from app.models import User
from app.permissions import require
from app.schemas import SettingsOut, SettingsUpdate
from app.usage import micros_to_dollars, spend_today_micros

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _out(db: Session, request: Request) -> SettingsOut:
    current = owner_settings.load(db, request.app.state.settings)
    return SettingsOut(
        daily_spend_cap_usd=current.daily_spend_cap_usd,
        timezone=current.timezone,
        spend_today_usd=micros_to_dollars(spend_today_micros(db, current.timezone)),
    )


@router.get("", response_model=SettingsOut)
def read_settings(request: Request, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    return _out(db, request)


@router.patch("", response_model=SettingsOut, dependencies=[Depends(require("change_settings"))])
def update_settings(
    body: SettingsUpdate, request: Request, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    sent = body.model_fields_set
    if "daily_spend_cap_usd" in sent:
        cap = body.daily_spend_cap_usd
        owner_settings.save(db, owner_settings.CAP_KEY, None if cap is None else round(cap, 2))
    if "timezone" in sent and body.timezone is not None:
        owner_settings.save(db, owner_settings.TZ_KEY, body.timezone)
    db.commit()
    return _out(db, request)
