"""AD-85: every completed run has its token counts and cost on its run record."""
from app.models import UsageRecord
from app.runners import RunnerError, Usage
from tests.chat_helpers import post, runs, setup_team


def test_completed_run_records_tokens_and_cost(owner_client, stub, app):
    stub.model = "claude-opus-5-5"
    pid = setup_team(owner_client)
    stub.script("Plan is ready.")
    post(owner_client, pid, "@ceo plan the launch")

    [run] = runs(owner_client, pid)
    assert run["status"] == "done"
    assert run["model"] == "claude-opus-5-5"
    assert run["tokens_in"] > 0 and run["tokens_out"] == 3
    expected = run["tokens_in"] * 4 + run["tokens_out"] * 20
    assert run["cost_usd"] == round(expected / 1_000_000, 6)

    with app.state.db.SessionLocal() as s:
        [row] = s.query(UsageRecord).all()
        assert row.run_id == run["id"] and row.cost_micros == expected


def test_each_run_in_a_handoff_chain_is_charged(owner_client, stub, app):
    stub.model = "claude-opus-5-5"
    pid = setup_team(owner_client)
    stub.script("@cto please draft the API", "Draft done.")
    post(owner_client, pid, "@ceo start the API work")
    got = runs(owner_client, pid)
    assert len(got) == 2 and all(r["cost_usd"] > 0 for r in got)
    with app.state.db.SessionLocal() as s:
        assert s.query(UsageRecord).count() == 2


def test_refused_run_is_still_charged(owner_client, stub, app):
    stub.model = "claude-opus-5-5"
    pid = setup_team(owner_client)
    stub.script(RunnerError("refused", "The model declined to answer this message.",
                            model="claude-opus-5-5", usage=Usage(100, 5)))
    post(owner_client, pid, "@ceo hello")
    [run] = runs(owner_client, pid)
    assert run["status"] == "failed"
    assert (run["tokens_in"], run["tokens_out"]) == (100, 5)
    assert run["cost_usd"] == round((100 * 4 + 5 * 20) / 1_000_000, 6)


def test_failed_call_without_usage_costs_nothing(owner_client, stub, app):
    pid = setup_team(owner_client)
    stub.script(RunnerError("timeout", "The provider did not answer in time."))
    post(owner_client, pid, "@ceo hello")
    [run] = runs(owner_client, pid)
    assert run["status"] == "failed" and run["cost_usd"] == 0 and run["model"] == ""
    with app.state.db.SessionLocal() as s:
        assert s.query(UsageRecord).count() == 0


def test_stub_runs_are_free(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@ceo hi")
    [run] = runs(owner_client, pid)
    assert run["model"] == "stub" and run["cost_usd"] == 0 and run["tokens_in"] > 0
