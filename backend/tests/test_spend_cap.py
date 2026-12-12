"""AD-80: once today's spend reaches the daily cap, new runs are refused with a message in chat."""
from app.models import UsageRecord
from tests.chat_helpers import messages, post, runs, setup_team


def spend(app, micros):
    with app.state.db.SessionLocal() as s:
        s.add(UsageRecord(model="claude-opus-5-5", tokens_in=0, tokens_out=0, cost_micros=micros))
        s.commit()


def test_run_after_the_cap_is_refused_with_a_message(owner_client, stub, app):
    pid = setup_team(owner_client)
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 1})
    spend(app, 1_000_000)
    post(owner_client, pid, "@ceo plan the launch")

    assert stub.requests == []  # the model was never called
    [run] = runs(owner_client, pid)
    assert run["status"] == "failed" and "daily cap" in run["error"]
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system"
    assert "reached the daily cap of $1.00" in last["content"] and "Raise the cap in Settings" in last["content"]


def test_under_the_cap_runs_normally(owner_client, stub, app):
    pid = setup_team(owner_client)
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 1})
    spend(app, 999_999)
    post(owner_client, pid, "@ceo hi")
    assert runs(owner_client, pid)[0]["status"] == "done"


def test_a_new_cap_applies_on_the_next_run(owner_client, stub, app):
    pid = setup_team(owner_client)
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 1})
    spend(app, 2_000_000)
    post(owner_client, pid, "@ceo first")
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 5})
    post(owner_client, pid, "@ceo second")
    statuses = [r["status"] for r in sorted(runs(owner_client, pid), key=lambda r: r["id"])]
    assert statuses == ["failed", "done"]


def test_no_cap_means_no_check(owner_client, stub, app):
    pid = setup_team(owner_client)
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": None})
    spend(app, 10**9)
    post(owner_client, pid, "@ceo hi")
    assert runs(owner_client, pid)[0]["status"] == "done"


def test_cap_reached_mid_chain_stops_the_rest_with_one_message(owner_client, stub, app):
    stub.model = "claude-opus-5-5"
    pid = setup_team(owner_client)
    # Just under the cap, so the first reply's cost crosses it.
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 1})
    spend(app, 999_900)
    stub.script("@cto and @se1 please start")
    post(owner_client, pid, "@ceo kick off")
    got = sorted(runs(owner_client, pid), key=lambda r: r["id"])
    assert [r["status"] for r in got] == ["done", "failed"]
    system = [m for m in messages(owner_client, pid) if m["sender_type"] == "system"]
    assert len(system) == 1 and "daily cap" in system[0]["content"]
