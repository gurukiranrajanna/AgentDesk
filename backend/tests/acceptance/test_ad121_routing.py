"""AD-121 acceptance: every @ form and both delegation limits, end to end through the chat API.

Covers AD-8 (parser), AD-9 (limits), AD-10 (unknown handles). Cross-project routing (AD-41, AD-45) is a V2
ticket; here we only check that the V1 router finds an agent by project slug and explains a wrong one.
"""
import httpx
import pytest

from tests.chat_helpers import messages, post, runs, setup_team
from tests.flow_helpers import FakeN8n, add_flow, flow_settings


@pytest.fixture
def settings(settings):  # noqa: F811 - narrows the shared fixture
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    app.state.flow_transport = fake.transport
    return fake


def agent_id(client, pid, handle):
    return next(a["id"] for a in client.get(f"/api/projects/{pid}/agents").json() if a["handle"] == handle)


def test_plain_handle_runs_that_agent(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("On it.")
    sent = post(owner_client, pid, "@cto can you look at this?")
    (run,) = runs(owner_client, pid, message_id=sent["id"])
    assert run["agent_id"] == agent_id(owner_client, pid, "cto")
    assert messages(owner_client, pid)[-1]["content"] == "On it."


def test_handle_is_case_insensitive_and_ignores_punctuation(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Yes.", "Also yes.")
    sent = post(owner_client, pid, "@CTO, and @Se1.")
    ran = {r["agent_id"] for r in runs(owner_client, pid, message_id=sent["id"])}
    assert ran == {agent_id(owner_client, pid, "cto"), agent_id(owner_client, pid, "se1")}


def test_mention_in_code_or_email_runs_nothing(owner_client, stub):
    pid = setup_team(owner_client)
    sent = post(owner_client, pid, "write to owner@example.com and keep `@cto` as is")
    assert runs(owner_client, pid, message_id=sent["id"]) == []


def test_project_slug_form_finds_the_agent_in_that_project(owner_client, stub):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Mobile App"}).json()["id"]
    owner_client.post(f"/api/projects/{other}/agents", json={"name": "Tester", "handle": "qa"})
    stub.script("Checked.")
    sent = post(owner_client, pid, "@mobile-app/qa please check")
    (run,) = runs(owner_client, pid, message_id=sent["id"])
    assert run["agent_id"] == agent_id(owner_client, other, "qa")


def test_wrong_project_slug_is_explained(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@nowhere/cto hello")
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system" and "nowhere" in last["content"]


def test_flow_form_calls_the_flow(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", needs_approval=False)
    n8n.reply = httpx.Response(200, json={"text": "All good."})
    post(owner_client, pid, "@flow:standup")
    assert len(n8n.calls) == 1
    assert messages(owner_client, pid)[-1]["content"].endswith("All good.")


def test_unknown_handle_gets_a_reply_and_known_ones_still_run(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Here.")
    sent = post(owner_client, pid, "@ghost @cto hello")
    assert len(runs(owner_client, pid, message_id=sent["id"])) == 1
    assert any("@ghost" in m["content"] and m["sender_type"] == "system" for m in messages(owner_client, pid))


def test_limit_one_handoff_depth_stops_at_3(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script(*["@se1 your turn", "@cto your turn"] * 5)
    post(owner_client, pid, "@cto start")
    assert max(r["depth"] for r in runs(owner_client, pid)) == 3
    assert "depth 3" in messages(owner_client, pid)[-1]["content"]


def test_limit_two_steps_per_owner_message(owner_client, stub, app, settings):
    app.state.settings = settings.model_copy(update={"max_steps_per_message": 2})
    pid = setup_team(owner_client)
    stub.script(*["Done."] * 5)
    post(owner_client, pid, "@ceo @cto @se1 @tester")
    assert len(runs(owner_client, pid)) == 2
    assert messages(owner_client, pid)[-1]["content"].startswith("Stopped after 2 agent steps")
