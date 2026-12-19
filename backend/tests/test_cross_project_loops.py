"""AD-45: handoffs between agents in different projects keep the same limits as handoffs inside one:
a loop stops at depth 3, and a refused summon breaks the chain."""
import pytest

from app.chat.service import MAX_DEPTH
from tests.chat_helpers import KEY, messages, post, runs


@pytest.fixture
def world(owner_client):
    """Shop (@pm), Legal (@counsel) and Ops (@ops), one key."""
    ids = {}
    for name, handle in (("Shop", "pm"), ("Legal", "counsel"), ("Ops", "ops")):
        pid = owner_client.post("/api/projects", json={"name": name}).json()["id"]
        owner_client.post(f"/api/projects/{pid}/agents", json={"name": handle.title(), "handle": handle, "colour": "#224466"})
        ids[name.lower()] = pid
    owner_client.post("/api/keys", json={"api_key": KEY})
    return ids


def agent_messages(client, pid):
    return [m for m in messages(client, pid) if m["sender_type"] == "agent"]


def test_a_loop_between_two_projects_stops_at_depth_3(owner_client, world, stub):
    # @pm summons counsel, counsel hands back to @pm, and so on forever if nothing stops it.
    stub.script(*["@legal/counsel over to you", "@pm back to you"] * 5)
    post(owner_client, world["shop"], "@pm start")
    done = runs(owner_client, world["shop"])
    assert sorted(r["depth"] for r in done) == list(range(MAX_DEPTH + 1))
    assert len(stub.requests) == MAX_DEPTH + 1
    last = messages(owner_client, world["shop"])[-1]
    assert last["sender_type"] == "system"
    assert last["content"] == (
        f"@legal/counsel handed off to @pm, but handoffs stop at depth {MAX_DEPTH}. Reply to carry on."
    )


def test_every_reply_in_the_loop_stays_in_the_thread_that_started_it(owner_client, world, stub):
    stub.script(*["@legal/counsel over to you", "@pm back to you"] * 5)
    post(owner_client, world["shop"], "@pm start")
    assert len(agent_messages(owner_client, world["shop"])) == MAX_DEPTH + 1
    assert messages(owner_client, world["legal"]) == []


def test_a_loop_through_three_projects_stops_at_depth_3(owner_client, world, stub):
    stub.script("@legal/counsel one", "@ops/ops two", "@pm three", "@legal/counsel four", "@ops/ops five")
    post(owner_client, world["shop"], "@pm go")
    assert len(stub.requests) == MAX_DEPTH + 1
    assert "@pm handed off to @legal/counsel, but handoffs stop at depth 3" in messages(owner_client, world["shop"])[-1]["content"]


def test_each_step_of_the_loop_is_in_the_summon_log(owner_client, world, stub):
    stub.script(*["@legal/counsel over to you", "@pm back to you"] * 5)
    post(owner_client, world["shop"], "@pm start")
    log = owner_client.get(f"/api/projects/{world['legal']}/summons").json()
    # Counsel ran at depths 1 and 3. @pm is at home in Shop, so its turns aren't summons.
    assert [(r["outcome"], r["by_agent"]) for r in log] == [("ran", "@pm"), ("ran", "@pm")]


def test_a_refused_summon_breaks_the_chain(owner_client, world, stub):
    owner_client.patch(f"/api/projects/{world['ops']}", json={"summons": "off"})
    stub.script("@legal/counsel please check", "@ops/ops can you deploy?")
    post(owner_client, world["shop"], "@pm go")
    assert len(stub.requests) == 2
    assert messages(owner_client, world["shop"])[-1]["content"] == (
        "Ops doesn't let other projects summon its agents, so @ops/ops didn't run."
    )


def test_the_step_limit_still_applies_across_projects(owner_client, world, stub, app):
    """Fan-out: each reply mentions both others, so the queue grows faster than the depth does."""
    stub.script(*["@legal/counsel and @ops/ops", "@pm and @ops/ops", "@pm and @legal/counsel"] * 10)
    post(owner_client, world["shop"], "@pm go")
    assert len(stub.requests) <= 12
    assert all(r["depth"] <= MAX_DEPTH for r in runs(owner_client, world["shop"]))
