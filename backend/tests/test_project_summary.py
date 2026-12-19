"""AD-115: the project header counts match the board and the approvals list."""
from tests.chat_helpers import KEY, post, setup_team


def summary(client, pid):
    r = client.get(f"/api/projects/{pid}/summary")
    assert r.status_code == 200, r.text
    return r.json()


def test_counts_match_the_board_and_approvals(owner_client, stub):
    pid = setup_team(owner_client)
    tasks = f"/api/projects/{pid}/tasks"
    owner_client.post(tasks, json={"title": "A"})
    owner_client.post(tasks, json={"title": "B", "status": "in_progress"})
    owner_client.post(tasks, json={"title": "C", "status": "done"})
    stub.script("Ready.\nApproval needed: publish the page\nApproval needed: email the client")
    post(owner_client, pid, "@ceo go")
    first = owner_client.get(f"/api/projects/{pid}/approvals").json()[0]
    owner_client.post(f"/api/approvals/{first['id']}/reject")

    s = summary(owner_client, pid)
    board = owner_client.get(tasks).json()
    pending = owner_client.get(f"/api/projects/{pid}/approvals", params={"status": "pending"}).json()
    assert s["agents"] == len(owner_client.get(f"/api/projects/{pid}/agents").json()) == 5
    assert s["open_tasks"] == len([t for t in board if t["status"] != "done"]) == 2
    assert s["approvals_waiting"] == len(pending) == 1


def test_key_status_and_model(owner_client):
    pid = setup_team(owner_client)
    s = summary(owner_client, pid)
    assert s["key"] == {"status": "set", "last4": KEY[-4:], "source": "default", "provider": "anthropic"}
    assert s["model"] == "stub"


def test_missing_key_is_reported(owner_client):
    pid = setup_team(owner_client, with_key=False)
    assert summary(owner_client, pid)["key"] == {"status": "missing", "last4": None, "source": None, "provider": None}


def test_counts_are_per_project(owner_client):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Empty"}).json()["id"]
    owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "A"})
    s = summary(owner_client, other)
    assert (s["agents"], s["open_tasks"], s["approvals_waiting"]) == (0, 0, 0)


def test_unknown_project_is_not_found(owner_client):
    assert owner_client.get("/api/projects/999/summary").status_code == 404
