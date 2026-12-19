"""AD-118: the workspace's summon log, filtered by project, agent, outcome and date, newest first."""
from datetime import datetime

import pytest

from app.models import Summon, Workspace
from tests.chat_helpers import KEY
from tests.workspace_helpers import workspace_id


@pytest.fixture
def ids(owner_client):
    out = {}
    for name, handle in (("Shop", "pm"), ("Legal", "counsel"), ("Ops", "ops")):
        pid = owner_client.post("/api/projects", json={"name": name}).json()["id"]
        aid = owner_client.post(f"/api/projects/{pid}/agents", json={"name": handle, "handle": handle, "colour": "#224466"}).json()["id"]
        out[name.lower()] = pid
        out[handle] = aid
    owner_client.post("/api/keys", json={"api_key": KEY})
    return out


def add(session, ids, source, target, handle, when, outcome="ran", by=None, ws=None):
    names = {"shop": "Shop", "legal": "Legal", "ops": "Ops"}
    row = Summon(
        workspace_id=ws or workspace_id(session),
        source_project_id=ids[source], source_project_name=names[source],
        target_project_id=ids[target], target_project_name=names[target],
        agent_id=ids[handle], agent_handle=handle,
        by_agent_id=ids[by] if by else None, by_agent_mention=f"@{by}" if by else "",
        outcome=outcome, reason="" if outcome == "ran" else "No.", created_at=when,
    )
    session.add(row)
    session.commit()
    return row.id


@pytest.fixture
def log(session, ids):
    """Four summons across three days (UTC)."""
    return {
        "a": add(session, ids, "shop", "legal", "counsel", datetime(2026, 12, 10, 9)),
        "b": add(session, ids, "ops", "legal", "counsel", datetime(2026, 12, 11, 9), outcome="refused"),
        "c": add(session, ids, "shop", "ops", "ops", datetime(2026, 12, 11, 20), by="pm"),
        "d": add(session, ids, "legal", "shop", "pm", datetime(2026, 12, 12, 9)),
    }


def query(client, **params):
    r = client.get("/api/audit/summons", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def got(client, **params):
    return [row["id"] for row in query(client, **params)["items"]]


def test_everything_newest_first(owner_client, log):
    assert got(owner_client) == [log["d"], log["c"], log["b"], log["a"]]


def test_by_project_counts_source_and_target(owner_client, ids, log):
    assert got(owner_client, project_id=ids["ops"]) == [log["c"], log["b"]]
    assert got(owner_client, project_id=ids["shop"]) == [log["d"], log["c"], log["a"]]


def test_by_agent_counts_summoned_and_handing_off(owner_client, ids, log):
    assert got(owner_client, agent_id=ids["counsel"]) == [log["b"], log["a"]]
    assert got(owner_client, agent_id=ids["pm"]) == [log["d"], log["c"]]


def test_by_outcome(owner_client, log):
    assert got(owner_client, outcome="refused") == [log["b"]]


def test_by_date_in_utc(owner_client, log):
    assert got(owner_client, **{"from": "2026-12-11", "to": "2026-12-11"}) == [log["c"], log["b"]]
    assert got(owner_client, **{"from": "2026-12-12"}) == [log["d"]]
    assert got(owner_client, to="2026-12-10") == [log["a"]]


def test_dates_are_read_in_the_owners_time_zone(owner_client, log):
    """20:00 UTC on the 11th is 01:30 on the 12th in Kolkata."""
    owner_client.patch("/api/settings", json={"timezone": "Asia/Kolkata"})
    page = query(owner_client, **{"from": "2026-12-12", "to": "2026-12-12"})
    assert page["timezone"] == "Asia/Kolkata"
    assert [row["id"] for row in page["items"]] == [log["d"], log["c"]]


def test_filters_combine(owner_client, ids, log):
    assert got(owner_client, project_id=ids["legal"], outcome="ran", **{"from": "2026-12-11"}) == [log["d"]]


def test_paging(owner_client, log):
    first = query(owner_client, limit=3)
    assert [r["id"] for r in first["items"]] == [log["d"], log["c"], log["b"]]
    assert first["next_before_id"] == log["b"]
    second = query(owner_client, limit=3, before_id=first["next_before_id"])
    assert [r["id"] for r in second["items"]] == [log["a"]]
    assert second["next_before_id"] is None


def test_rows_read_like_the_project_log(owner_client, ids, log):
    row = query(owner_client, project_id=ids["ops"])["items"][0]
    assert row["agent_mention"] == "@ops/ops"
    assert (row["source_project_name"], row["target_project_name"]) == ("Shop", "Ops")
    assert row["by_agent"] == "@pm"


def test_a_backwards_range_is_refused(owner_client, log):
    r = owner_client.get("/api/audit/summons", params={"from": "2026-12-12", "to": "2026-12-10"})
    assert r.status_code == 422
    assert r.json()["error"]["message"] == "The from date is after the to date."


@pytest.mark.parametrize("param", ["project_id", "agent_id"])
def test_an_unknown_project_or_agent_is_not_found(owner_client, log, param):
    assert owner_client.get("/api/audit/summons", params={param: 9999}).status_code == 404


def test_another_workspaces_summons_never_show(owner_client, session, ids, log):
    other = Workspace(name="Elsewhere")
    session.add(other)
    session.commit()
    hidden = add(session, ids, "shop", "legal", "counsel", datetime(2026, 12, 13), ws=other.id)
    assert hidden not in got(owner_client)


def test_a_real_summon_shows_up(owner_client, ids, stub):
    stub.script("Looks fine.")
    owner_client.post(f"/api/projects/{ids['shop']}/messages", json={"content": "@legal/counsel ok?"})
    [row] = query(owner_client)["items"]
    assert (row["source_project_name"], row["target_project_name"], row["outcome"]) == ("Shop", "Legal", "ran")
