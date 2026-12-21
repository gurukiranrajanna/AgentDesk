"""Token usage, cost estimates and today's spend (AD-73).

Prices are US dollars per million tokens, from Anthropic's and OpenAI's public price lists (AD-158 added
OpenAI's, read Dec 19 2026). Runs on a free provider such as Ollama are recorded as "ollama/<model>" and cost $0.
A model that isn't listed is priced at the highest listed rate, so the daily
cap errs on the side of stopping early rather than overspending.
"""
import math
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import UsageRecord, utcnow
from app.providers import FREE_PREFIX

MICROS_PER_DOLLAR = 1_000_000


@dataclass(frozen=True)
class Price:
    input_per_mtok: float
    output_per_mtok: float


PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(4.0, 20.0),
    "claude-sonnet-5-5": Price(2.0, 10.0),
    "claude-haiku-5-5": Price(0.10, 0.50),
    "claude-fable-5-2": Price(8.0, 40.0),
    "gpt-6.3-astra": Price(8.0, 40.0),
    "gpt-6.2-sol": Price(2.0, 10.0),
    "gpt-6.1-terra": Price(1.0, 5.0),
    "gpt-6-luna": Price(0.10, 0.50),
}
# The offline stub runner (AD-18) costs nothing.
FREE_MODELS = {"stub"}
FALLBACK_PRICE = max(PRICES.values(), key=lambda p: (p.output_per_mtok, p.input_per_mtok))


def price_for(model: str) -> Price:
    if model in FREE_MODELS or model.startswith(FREE_PREFIX):
        return Price(0.0, 0.0)
    return PRICES.get(model, FALLBACK_PRICE)


def cost_micros(model: str, input_tokens: int, output_tokens: int) -> int:
    """Estimated cost of one call in micro-dollars, rounded up."""
    p = price_for(model)
    # $/MTok equals micro-dollars per token; Decimal keeps 0.1-style rates exact.
    exact = input_tokens * Decimal(str(p.input_per_mtok)) + output_tokens * Decimal(str(p.output_per_mtok))
    return math.ceil(exact)


def record_usage(
    db: Session,
    model: str,
    input_tokens: int,
    output_tokens: int,
    run_id: int | None = None,
    llm_key_id: int | None = None,
) -> UsageRecord:
    """Add one usage row to the session (the caller commits)."""
    tokens_in, tokens_out = max(0, input_tokens), max(0, output_tokens)
    row = UsageRecord(
        run_id=run_id,
        llm_key_id=llm_key_id,
        model=model,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_micros=cost_micros(model, tokens_in, tokens_out),
    )
    db.add(row)
    return row


def day_start_utc(tz: str = "UTC", now: datetime | None = None) -> datetime:
    """Start of the owner's current day, as naive UTC like the stored times."""
    zone = ZoneInfo(tz)
    local_now = (now or datetime.now(UTC)).astimezone(zone)
    start_local = datetime.combine(local_now.date(), time.min, tzinfo=zone)
    return start_local.astimezone(UTC).replace(tzinfo=None)


def spend_today_micros(db: Session, tz: str = "UTC", now: datetime | None = None) -> int:
    """Today's total spend in micro-dollars, in one query."""
    start = day_start_utc(tz, now)
    end = start + timedelta(days=1)
    q = select(func.coalesce(func.sum(UsageRecord.cost_micros), 0)).where(
        UsageRecord.created_at >= start, UsageRecord.created_at < end
    )
    return int(db.execute(q).scalar_one())


def micros_to_dollars(micros: int) -> float:
    return round(micros / MICROS_PER_DOLLAR, 6)


__all__ = [
    "FALLBACK_PRICE", "PRICES", "Price", "cost_micros", "day_start_utc", "micros_to_dollars",
    "price_for", "record_usage", "spend_today_micros", "utcnow",
]
