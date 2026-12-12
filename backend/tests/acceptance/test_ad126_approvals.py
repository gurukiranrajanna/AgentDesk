"""AD-126 acceptance: nothing runs before approval, only the owner can approve and a decided request cannot
change. Covers AD-27 (card), AD-28 (list, frontend ApprovalsPage.test.tsx), AD-92 (API).
"""
import pytest
from fastapi.testclient import TestClient

from tests.chat_helpers import messages, post, runs, setup_team


def one(c, pid, approval_id):
    return next(a for a in c.get(f"/api/projects/{pid}/approvals").json() if a["id"] == approval_id)


def ask(c, stub, pid):
    stub.script("Draft is ready.\nApproval needed: email the launch note to the list")
    post(c, pid, "@ceo prepare the launch")
    [approval] = c.get(f"/api/projects/{pid}/approvals").json()
    return approval


def test_nothing_runs_before_approval(owner_client, stub):
    c = owner_client
    pid = setup_team(c)
    a = ask(c, stub, pid)
    assert a["status"] == "pending"
    assert len(runs(c, pid)) == 1  # only the run that asked
    assert stub.requests and len(stub.requests) == 1

    stub.script("Sent.")
    r = c.post(f"/api/approvals/{a['id']}/approve")
    assert r.status_code == 200
    assert len(runs(c, pid)) == 2
    assert messages(c, pid)[-1]["content"] == "Sent."


def test_rejected_request_runs_nothing(owner_client, stub):
    c = owner_client
    pid = setup_team(c)
    a = ask(c, stub, pid)
    c.post(f"/api/approvals/{a['id']}/reject")
    assert len(runs(c, pid)) == 1


def test_only_the_owner_can_approve(owner_client, stub, app):
    c = owner_client
    pid = setup_team(c)
    a = ask(c, stub, pid)
    with TestClient(app, base_url="http://127.0.0.1:8000") as stranger:
        assert stranger.post(f"/api/approvals/{a['id']}/approve").status_code == 401
        assert stranger.get("/api/approvals").status_code == 401
    # A signed-in owner without the CSRF header is refused too.
    token = c.headers.pop("X-CSRF-Token")
    try:
        assert c.post(f"/api/approvals/{a['id']}/approve").status_code == 403
    finally:
        c.headers["X-CSRF-Token"] = token
    assert one(c, pid, a["id"])["status"] == "pending"


@pytest.mark.parametrize(("first", "second"), [("approve", "reject"), ("reject", "approve"), ("approve", "approve")])
def test_a_decided_request_cannot_change(owner_client, stub, first, second):
    c = owner_client
    pid = setup_team(c)
    a = ask(c, stub, pid)
    decided = c.post(f"/api/approvals/{a['id']}/{first}").json()
    r = c.post(f"/api/approvals/{a['id']}/{second}")
    assert r.status_code == 409
    after = one(c, pid, a["id"])
    assert after["status"] == decided["status"] and after["decided_at"] == decided["decided_at"]


def test_list_puts_pending_first(owner_client, stub):
    c = owner_client
    pid = setup_team(c)
    first = ask(c, stub, pid)
    c.post(f"/api/approvals/{first['id']}/approve")
    stub.script("Ready.\nApproval needed: buy the domain")
    post(c, pid, "@cto set up the domain")
    listed = c.get("/api/approvals").json()
    assert [a["status"] for a in listed][:1] == ["pending"]
