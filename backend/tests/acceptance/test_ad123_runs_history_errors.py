"""AD-123 acceptance: every reply has a run record, paging returns the right pages and bad input returns the
standard error. Covers AD-11, AD-88, AD-89, AD-90.
"""
import pytest

from app.models import Message
from tests.chat_helpers import messages, post, runs, setup_team


def test_every_agent_reply_has_a_run_record(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("First.", "Second.", "Third.")
    post(owner_client, pid, "@ceo @cto hello")
    post(owner_client, pid, "@tester and you?")
    replies = [m for m in messages(owner_client, pid) if m["sender_type"] == "agent"]
    assert len(replies) == 3
    by_reply = {r["reply_message_id"]: r for r in runs(owner_client, pid)}
    for m in replies:
        run = by_reply[m["id"]]
        assert run["status"] == "done" and run["agent_id"] == m["agent_id"]


def test_paging_returns_the_right_pages(owner_client, app):
    pid = owner_client.post("/api/projects", json={"name": "Chat"}).json()["id"]
    with app.state.db.SessionLocal() as s:
        s.add_all(Message(project_id=pid, sender_type="user", content=f"m{i}") for i in range(25))
        s.commit()
    url = f"/api/projects/{pid}/messages"
    first = owner_client.get(url, params={"limit": 10}).json()
    second = owner_client.get(url, params={"limit": 10, "before": first["next_cursor"]}).json()
    third = owner_client.get(url, params={"limit": 10, "before": second["next_cursor"]}).json()
    assert [m["content"] for m in first["items"]] == [f"m{i}" for i in range(24, 14, -1)]
    assert [m["content"] for m in second["items"]] == [f"m{i}" for i in range(14, 4, -1)]
    assert [m["content"] for m in third["items"]] == [f"m{i}" for i in range(4, -1, -1)]
    assert third["next_cursor"] is None


def _standard(body):
    err = body["error"]
    assert isinstance(err["code"], str) and isinstance(err["message"], str)
    assert isinstance(err.get("details", []), list)
    return err


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/api/projects", {}),
        ("post", "/api/projects", {"name": ""}),
        ("post", "/api/projects", {"name": "x", "surprise": 1}),
        ("get", "/api/projects/not-a-number", None),
        ("get", "/api/projects/1/messages?limit=0", None),
    ],
)
def test_bad_input_returns_the_standard_error(owner_client, method, path, body):
    r = getattr(owner_client, method)(path, **({"json": body} if body is not None else {}))
    assert r.status_code == 422
    err = _standard(r.json())
    assert err["details"], "a 422 names the field that was wrong"
    assert all("field" in d and "message" in d for d in err["details"])


def test_missing_things_return_the_standard_error(owner_client):
    r = owner_client.get("/api/projects/999")
    assert r.status_code == 404
    _standard(r.json())
