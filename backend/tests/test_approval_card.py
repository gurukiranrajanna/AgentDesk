"""AD-27: an agent's request shows as a card in chat, and nothing runs until the owner approves."""
from tests.chat_helpers import messages, post, runs, setup_team


def ask(client, stub, pid):
    stub.script("Ready.\nApproval needed: publish the pricing page")
    post(client, pid, "@ceo get pricing live")
    return client.get(f"/api/projects/{pid}/approvals").json()[0]


def test_request_shows_as_a_card_message(owner_client, stub):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    card = messages(owner_client, pid)[-1]
    assert card["approval_id"] == a["id"] and card["sender_type"] == "system"


def test_nothing_runs_until_approved_then_the_agent_carries_on(owner_client, stub):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    assert len(runs(owner_client, pid)) == 1  # only the run that asked

    stub.script("Published.")
    r = owner_client.post(f"/api/approvals/{a['id']}/approve")
    follow = r.json()["follow_up_message_id"]
    assert follow is not None
    chat = messages(owner_client, pid)
    approved = next(m for m in chat if m["id"] == follow)
    assert approved["sender_type"] == "user" and approved["content"].startswith("@ceo Approved: publish the pricing page")
    assert chat[-1]["content"] == "Published."
    got = runs(owner_client, pid, message_id=follow)
    assert len(got) == 1 and got[0]["status"] == "done"


def test_rejection_is_recorded_and_runs_nothing(owner_client, stub):
    pid = setup_team(owner_client)
    a = ask(owner_client, stub, pid)
    r = owner_client.post(f"/api/approvals/{a['id']}/reject")
    assert r.json()["status"] == "rejected"
    note = messages(owner_client, pid)[-1]
    assert note["content"].startswith("Rejected CEO's request: publish the pricing page")
    assert "@" not in note["content"]
    assert len(runs(owner_client, pid)) == 1
