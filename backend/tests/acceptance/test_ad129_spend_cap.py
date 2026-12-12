"""AD-129 acceptance: a run after the cap is refused with a chat message and a new cap value applies on the
next run. Covers AD-80 (check), AD-85 (cost per run), AD-94 (settings API); the settings page (AD-79) is in
frontend/src/pages/SpendCap.test.tsx.
"""
from app.models import UsageRecord
from tests.chat_helpers import messages, post, runs, setup_team


def spend(app, dollars):
    with app.state.db.SessionLocal() as s:
        s.add(UsageRecord(model="claude-opus-5-5", tokens_in=0, tokens_out=0, cost_micros=int(dollars * 1_000_000)))
        s.commit()


def test_run_after_the_cap_is_refused_with_a_chat_message(owner_client, stub, app):
    c = owner_client
    pid = setup_team(c)
    assert c.patch("/api/settings", json={"daily_spend_cap_usd": 2}).json()["daily_spend_cap_usd"] == 2
    spend(app, 2.5)
    post(c, pid, "@cto plan the sprint")
    assert stub.requests == []
    [run] = runs(c, pid)
    assert run["status"] == "failed"
    note = messages(c, pid)[-1]
    assert note["sender_type"] == "system" and "daily cap of $2.00" in note["content"]


def test_a_new_cap_applies_on_the_next_run(owner_client, stub, app):
    c = owner_client
    pid = setup_team(c)
    c.patch("/api/settings", json={"daily_spend_cap_usd": 2})
    spend(app, 2.5)
    post(c, pid, "@cto first")
    c.patch("/api/settings", json={"daily_spend_cap_usd": 3})
    stub.script("Planned.")
    post(c, pid, "@cto second")
    statuses = [r["status"] for r in sorted(runs(c, pid), key=lambda r: r["id"])]
    assert statuses == ["failed", "done"]
    assert messages(c, pid)[-1]["content"] == "Planned."


def test_settings_show_spend_so_far(owner_client, app):
    spend(app, 1.25)
    got = owner_client.get("/api/settings").json()
    assert got["spend_today_usd"] == 1.25


def test_removing_the_cap_lets_runs_through(owner_client, stub, app):
    c = owner_client
    pid = setup_team(c)
    c.patch("/api/settings", json={"daily_spend_cap_usd": 1})
    spend(app, 5)
    c.patch("/api/settings", json={"daily_spend_cap_usd": None})
    post(c, pid, "@cto go")
    assert runs(c, pid)[0]["status"] == "done"
