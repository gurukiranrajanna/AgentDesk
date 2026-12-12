"""Owner settings stored in the database, with defaults from the environment (AD-94)."""
import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Setting, utcnow
from app.usage import MICROS_PER_DOLLAR

CAP_KEY = "daily_spend_cap_usd"
TZ_KEY = "timezone"


@dataclass(frozen=True)
class OwnerSettings:
    daily_spend_cap_usd: float | None
    timezone: str

    @property
    def cap_micros(self) -> int | None:
        if self.daily_spend_cap_usd is None:
            return None
        return round(self.daily_spend_cap_usd * MICROS_PER_DOLLAR)


def _stored(db: Session, key: str):
    row = db.get(Setting, key)
    return (True, json.loads(row.value)) if row is not None else (False, None)


def load(db: Session, defaults: Settings) -> OwnerSettings:
    has_cap, cap = _stored(db, CAP_KEY)
    has_tz, tz = _stored(db, TZ_KEY)
    return OwnerSettings(
        daily_spend_cap_usd=cap if has_cap else defaults.daily_spend_cap_usd,
        timezone=tz if has_tz else defaults.owner_timezone,
    )


def save(db: Session, key: str, value) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=json.dumps(value)))
    else:
        row.value = json.dumps(value)
        row.updated_at = utcnow()
