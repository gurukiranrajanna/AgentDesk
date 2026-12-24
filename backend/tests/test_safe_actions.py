"""AD-161: routine read-only steps go ahead without asking; everything else, unknown kinds included, still asks."""
import pytest

from app import actions, approvals
from tests.chat_helpers import messages, post, setup_team
from tests.flow_helpers import FakeN8n, add_flow, flow_settings


@pytest.fixture
def settings(settings):
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    app.state.flow_transport = fake.transport
    return fake


def pending(client, pid):
    return client.get(f"/api/projects/{pid}/approvals").json()


# -- the classifier ------------------------------------------------------------------------------------------


def test_only_read_only_kinds_are_on_the_allowlist():
    assert actions.SAFE, "the allowlist is empty"
    for kind in actions.SAFE:
        assert kind.startswith(("read_", "list_")), f"{kind} is on the allowlist but doesn't look read-only"
        assert actions.classify(kind).needs_approval is False


@pytest.mark.parametrize("kind", ["send_email", "delete_repo", "pay_invoice", "Read_File_And_Delete", "x" * 80])
def test_an_unknown_kind_asks(kind):
    decision = actions.classify(kind)
    assert decision.needs_approval is True
    assert decision.reason == actions.UNKNOWN


@pytest.mark.parametrize("kind", ["call_flow", "outbound_request", "write_artifact", "approve_artifact"])
def test_risky_kinds_ask_and_say_why(kind):
    decision = actions.classify(kind)
    assert decision.needs_approval is True and decision.reason == actions.ASKS[kind]


def test_no_kind_is_an_agents_request_and_asks():
    assert actions.classify(None) == actions.Decision(True, "agent_request", actions.ASKS["agent_request"])
    assert actions.classify("  ").needs_approval is True


def test_asks_read_the_kind_from_the_line():
    text = (
        "Approval needed (read_file): open the spec\n"
        "approval needed [Send Email]: mail the client\n"
        "Approval needed: buy the domain for $12\n"
        "```\nApproval needed (read_file): inside code\n```"
    )
    assert approvals.asks(text) == [
        approvals.Ask("read_file", "open the spec"),
        approvals.Ask("send_email", "mail the client"),
        approvals.Ask("", "buy the domain for $12"),
    ]
    assert approvals.approval_requests(text) == ["open the spec", "mail the client", "buy the domain for $12"]


def test_agents_are_told_which_kinds_go_ahead():
    for kind in actions.SAFE:
        assert kind in approvals.HOW_TO_ASK
    assert "Every other kind still waits" in approvals.HOW_TO_ASK


# -- in chat --------------------------------------------------------------------------------------------------


def test_a_read_only_step_goes_ahead_without_a_card(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Approval needed (list_artifacts): list the artifacts on this task")
    post(owner_client, pid, "@cto what do we have?")
    assert pending(owner_client, pid) == []
    note = messages(owner_client, pid)[-1]
    assert note["sender_type"] == "system" and note["approval_id"] is None
    assert note["content"] == (
        "@cto went ahead: list the artifacts on this task. Listing artifacts only reads, so it went ahead without asking."
    )


def test_an_unknown_kind_still_stops_for_approval(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Approval needed (send_email): mail the launch notes to the client")
    post(owner_client, pid, "@cto tell the client")
    [approval] = pending(owner_client, pid)
    assert approval["action_type"] == "send_email" and approval["reason"] == actions.UNKNOWN
    assert approval["description"] == "mail the launch notes to the client"


def test_an_untagged_ask_still_stops_for_approval(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Approval needed: buy the example.com domain for $12")
    post(owner_client, pid, "@cto get us a domain")
    [approval] = pending(owner_client, pid)
    assert approval["action_type"] == "agent_request" and approval["reason"] == actions.ASKS["agent_request"]


def test_a_mixed_reply_asks_only_for_the_risky_step(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Approval needed (read_file): read the spec\nApproval needed (call_flow): run @flow:deploy")
    post(owner_client, pid, "@cto ship it")
    [approval] = pending(owner_client, pid)
    assert approval["action_type"] == "call_flow" and approval["reason"] == actions.ASKS["call_flow"]


def test_a_flow_call_still_stops_for_approval_and_says_why(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "deploy", needs_approval=True)
    post(owner_client, pid, "@flow:deploy")
    assert n8n.calls == []
    [approval] = pending(owner_client, pid)
    assert approval["action_type"] == "call_flow"
    assert approval["reason"] == "Calling a flow sends a request outside AgentDesk."


def test_an_artifact_approval_says_why(owner_client):
    pid = setup_team(owner_client)
    aid = owner_client.post(f"/api/projects/{pid}/artifacts", json={"title": "Login spec", "content": "v1"}).json()["id"]
    owner_client.post(f"/api/projects/{pid}/artifacts/{aid}/state", json={"state": "reviewed"})
    assert owner_client.post(f"/api/projects/{pid}/artifacts/{aid}/state", json={"state": "approved"}).status_code == 202
    [approval] = pending(owner_client, pid)
    assert approval["action_type"] == "approve_artifact" and approval["reason"] == actions.ASKS["approve_artifact"]
