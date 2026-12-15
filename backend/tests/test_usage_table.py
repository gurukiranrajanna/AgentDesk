"""AD-73: the usage table logs each model call, and today's spend is one query."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import event

from app.models import UsageRecord
from app.usage import (
    FALLBACK_PRICE,
    PRICES,
    cost_micros,
    day_start_utc,
    micros_to_dollars,
    record_usage,
    spend_today_micros,
)


def test_cost_uses_the_model_price():
    # Opus 5.5: $4 in, $20 out per million tokens.
    assert cost_micros("claude-opus-5-5", 1_000_000, 0) == 4_000_000
    assert cost_micros("claude-opus-5-5", 0, 1_000_000) == 20_000_000
    assert cost_micros("claude-opus-5-5", 1000, 500) == 4_000 + 10_000


def test_fractional_rates_round_up_exactly():
    assert cost_micros("claude-haiku-5-5", 3, 0) == 1  # 0.3 micro-dollars rounds up
    assert cost_micros("claude-haiku-5-5", 10, 0) == 1


def test_unknown_model_uses_the_highest_price():
    assert FALLBACK_PRICE == max(PRICES.values(), key=lambda p: p.output_per_mtok)
    assert cost_micros("some-new-model", 1000, 1000) >= cost_micros("claude-opus-5-5", 1000, 1000)


def test_record_usage_saves_tokens_cost_and_time(session):
    row = record_usage(session, "claude-opus-5-5", 1200, 300)
    session.commit()
    saved = session.get(UsageRecord, row.id)
    assert (saved.model, saved.tokens_in, saved.tokens_out) == ("claude-opus-5-5", 1200, 300)
    assert saved.cost_micros == 1200 * 4 + 300 * 20
    assert saved.created_at is not None and saved.run_id is None


def test_spend_today_counts_only_today(session):
    now = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
    today = now.replace(tzinfo=None)
    session.add_all([
        UsageRecord(model="m", tokens_in=1, tokens_out=1, cost_micros=500, created_at=today),
        UsageRecord(model="m", tokens_in=1, tokens_out=1, cost_micros=250, created_at=today - timedelta(hours=14)),
        UsageRecord(model="m", tokens_in=1, tokens_out=1, cost_micros=9_999, created_at=today - timedelta(days=1)),
    ])
    session.commit()
    assert spend_today_micros(session, "UTC", now) == 750
    assert micros_to_dollars(750) == 0.00075


def test_spend_today_follows_the_owner_time_zone(session):
    # 20:00 UTC on Dec 11 is 01:30 on Dec 12 in Kolkata.
    now = datetime(2026, 12, 11, 20, 0, tzinfo=UTC)
    session.add(UsageRecord(model="m", tokens_in=0, tokens_out=0, cost_micros=100,
                            created_at=datetime(2026, 12, 11, 19, 0)))  # 00:30 Dec 12 local
    session.add(UsageRecord(model="m", tokens_in=0, tokens_out=0, cost_micros=7,
                            created_at=datetime(2026, 12, 11, 18, 0)))  # 23:30 Dec 11 local
    session.commit()
    assert day_start_utc("Asia/Kolkata", now) == datetime(2026, 12, 11, 18, 30)
    assert spend_today_micros(session, "Asia/Kolkata", now) == 100
    assert spend_today_micros(session, "UTC", now) == 107


def test_spend_today_is_one_query_and_zero_when_empty(session):
    statements = []
    engine = session.get_bind()
    listener = lambda *args: statements.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        assert spend_today_micros(session) == 0
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len([s for s in statements if s.lstrip().upper().startswith("SELECT")]) == 1


def test_usage_survives_project_and_run_deletion(owner_client, app):
    from app.models import Run
    from tests.test_project_delete_cascade import _seed

    db = app.state.db
    with db.SessionLocal() as s:
        project, key = _seed(s)
        run_id = s.query(Run.id).scalar()
        record_usage(s, "claude-opus-5-5", 10, 10, run_id=run_id, llm_key_id=key.id)
        s.commit()
        pid = project.id
    assert owner_client.delete(f"/api/projects/{pid}").status_code == 204
    with db.SessionLocal() as s:
        row = s.query(UsageRecord).one()
        assert row.run_id is None and row.cost_micros == 10 * 4 + 10 * 20
        assert row.llm_key_id is not None  # the owner's key is kept
