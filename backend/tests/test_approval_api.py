"""AD-92: agents ask for approval; only the owner decides, and a decided request can't change."""
from app.approvals import approval_requests
from tests.chat_helpers import messages, post, setup_team


def test_request_lines_are_found_outside_code():
    text = "Plan ready.\nApproval needed: buy the example.com domain for $12\n```\nApproval needed: not this\n```"
    assert approval_requests(text) == ["buy the example.com domain for $12"]


def ask(client, stub, pid, what="send the launch email to the list"):
    stub.script(f"Draft is ready.\nApproval needed: {what}")
    post(client, pid, "@ceo prepare the launch")
    return client.get(f"/api/projects/{pid}/approvals").json()[0]


def test_agent_reply_opens_a_pending_approval_with_a_chat_message(owner_client, stub):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    assert a["status"] == "pending" and a["description"] == "send the launch email to the list"
    assert a["requested_by_agent_id"] is not None and a["run_id"] is not None
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system" and "asks for your approval" in last["content"]


def test_owner_approves_once_and_cannot_change_it(owner_client, stub):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    r = owner_client.post(f"/api/approvals/{a['id']}/approve")
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["decided_at"]
    for action in ("approve", "reject"):
        r = owner_client.post(f"/api/approvals/{a['id']}/{action}")
        assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"


def test_reject_works_and_unknown_is_404(owner_client, stub):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    assert owner_client.post(f"/api/approvals/{a['id']}/reject").json()["status"] == "rejected"
    assert owner_client.post("/api/approvals/9999/approve").status_code == 404


def test_only_the_signed_in_owner_can_decide(client, owner_client, stub, app):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    from fastapi.testclient import TestClient
    with TestClient(app, base_url="http://127.0.0.1:8000") as stranger:
        r = stranger.post(f"/api/approvals/{a['id']}/approve")
        assert r.status_code in (401, 403)
    assert owner_client.get(f"/api/projects/{pid}/approvals").json()[0]["status"] == "pending"


def test_agents_are_told_how_to_ask(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@ceo hi")
    assert "Approval needed:" in stub.requests[-1].system
