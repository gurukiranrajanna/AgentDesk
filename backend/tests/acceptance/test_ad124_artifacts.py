"""AD-124 acceptance: an approval moves an artifact from reviewed to approved and earlier versions are never
changed. Covers AD-22, AD-23, AD-93 (and the API behind the AD-105 list and AD-106 buttons).
"""
from tests.chat_helpers import setup_team


def art(client, pid):
    return f"/api/projects/{pid}/artifacts"


def test_approval_moves_reviewed_to_approved(owner_client):
    c = owner_client
    pid = setup_team(c)
    aid = c.post(art(c, pid), json={"title": "Login spec", "content": "v1"}).json()["id"]
    assert c.post(f"{art(c, pid)}/{aid}/state", json={"state": "reviewed"}).status_code == 200

    asked = c.post(f"{art(c, pid)}/{aid}/state", json={"state": "approved"})
    assert asked.status_code == 202
    assert c.get(f"{art(c, pid)}/{aid}").json()["state"] == "reviewed"  # still waiting for the owner

    assert c.post(f"/api/approvals/{asked.json()['approval_id']}/approve").status_code == 200
    assert c.get(f"{art(c, pid)}/{aid}").json()["state"] == "approved"
    listed = c.get(art(c, pid), params={"state": "approved"}).json()
    assert [a["id"] for a in listed] == [aid]


def test_rejecting_keeps_it_reviewed(owner_client):
    c = owner_client
    pid = setup_team(c)
    aid = c.post(art(c, pid), json={"title": "Spec", "content": "v1"}).json()["id"]
    c.post(f"{art(c, pid)}/{aid}/state", json={"state": "reviewed"})
    approval = c.post(f"{art(c, pid)}/{aid}/state", json={"state": "approved"}).json()["approval_id"]
    c.post(f"/api/approvals/{approval}/reject")
    assert c.get(f"{art(c, pid)}/{aid}").json()["state"] == "reviewed"


def test_earlier_versions_are_never_changed(owner_client):
    c = owner_client
    pid = setup_team(c)
    aid = c.post(art(c, pid), json={"title": "Spec", "content": "first"}).json()["id"]
    before = c.get(f"{art(c, pid)}/{aid}/versions/1").json()
    c.post(f"{art(c, pid)}/{aid}/versions", json={"content": "second"})
    c.post(f"{art(c, pid)}/{aid}/versions", json={"content": "third"})

    assert c.get(f"{art(c, pid)}/{aid}/versions/1").json() == before
    assert c.get(f"{art(c, pid)}/{aid}/versions/2").json()["content"] == "second"
    assert [v["version_number"] for v in c.get(f"{art(c, pid)}/{aid}/versions").json()] == [3, 2, 1]
    # There is no route that edits or deletes a single version.
    assert c.patch(f"{art(c, pid)}/{aid}/versions/1", json={"content": "x"}).status_code in (404, 405)
    assert c.delete(f"{art(c, pid)}/{aid}/versions/1").status_code in (404, 405)


def test_a_new_version_sends_an_approved_artifact_back_to_draft(owner_client):
    c = owner_client
    pid = setup_team(c)
    aid = c.post(art(c, pid), json={"title": "Spec", "content": "v1"}).json()["id"]
    c.post(f"{art(c, pid)}/{aid}/state", json={"state": "reviewed"})
    approval = c.post(f"{art(c, pid)}/{aid}/state", json={"state": "approved"}).json()["approval_id"]
    c.post(f"/api/approvals/{approval}/approve")
    c.post(f"{art(c, pid)}/{aid}/versions", json={"content": "v2"})
    assert c.get(f"{art(c, pid)}/{aid}").json()["state"] == "draft"
    assert c.get(f"{art(c, pid)}/{aid}/versions/1").json()["content"] == "v1"
