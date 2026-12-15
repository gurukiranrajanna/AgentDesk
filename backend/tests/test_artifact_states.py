"""AD-23: artifacts move through draft, reviewed and approved, and approving needs the owner."""
from tests.chat_helpers import setup_team


def make(client, pid, title="Spec"):
    return client.post(f"/api/projects/{pid}/artifacts", json={"title": title, "content": "text"}).json()["id"]


def state(client, pid, aid, target):
    return client.post(f"/api/projects/{pid}/artifacts/{aid}/state", json={"state": target})


def current(client, pid, aid):
    return client.get(f"/api/projects/{pid}/artifacts/{aid}").json()["state"]


def test_review_then_approval_needs_the_owner(owner_client):
    pid = setup_team(owner_client)
    aid = make(owner_client, pid)
    assert state(owner_client, pid, aid, "reviewed").json()["artifact"]["state"] == "reviewed"

    r = state(owner_client, pid, aid, "approved")
    assert r.status_code == 202 and r.json()["artifact"]["state"] == "reviewed"
    approval_id = r.json()["approval_id"]
    # Asking again returns the same pending request.
    assert state(owner_client, pid, aid, "approved").json()["approval_id"] == approval_id
    pending = owner_client.get("/api/approvals", params={"status": "pending"}).json()
    assert [a["artifact_id"] for a in pending] == [aid]

    assert owner_client.post(f"/api/approvals/{approval_id}/approve").status_code == 200
    assert current(owner_client, pid, aid) == "approved"


def test_rejected_request_leaves_it_reviewed(owner_client):
    pid = setup_team(owner_client)
    aid = make(owner_client, pid)
    state(owner_client, pid, aid, "reviewed")
    approval_id = state(owner_client, pid, aid, "approved").json()["approval_id"]
    owner_client.post(f"/api/approvals/{approval_id}/reject")
    assert current(owner_client, pid, aid) == "reviewed"


def test_draft_cannot_skip_review(owner_client):
    pid = setup_team(owner_client)
    aid = make(owner_client, pid)
    r = state(owner_client, pid, aid, "approved")
    assert r.status_code == 409 and "draft to approved" in r.json()["error"]["message"]


def test_editing_cancels_a_pending_approval(owner_client):
    pid = setup_team(owner_client)
    aid = make(owner_client, pid)
    state(owner_client, pid, aid, "reviewed")
    approval_id = state(owner_client, pid, aid, "approved").json()["approval_id"]
    owner_client.post(f"/api/projects/{pid}/artifacts/{aid}/versions", json={"content": "new text"})
    assert current(owner_client, pid, aid) == "draft"
    assert owner_client.post(f"/api/approvals/{approval_id}/approve").status_code == 409
    assert current(owner_client, pid, aid) == "draft"


def test_approved_goes_back_to_draft(owner_client):
    pid = setup_team(owner_client)
    aid = make(owner_client, pid)
    state(owner_client, pid, aid, "reviewed")
    owner_client.post(f"/api/approvals/{state(owner_client, pid, aid, 'approved').json()['approval_id']}/approve")
    assert state(owner_client, pid, aid, "draft").json()["artifact"]["state"] == "draft"
