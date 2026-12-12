"""AD-26: a task saves with owner, status and project, and its status changes through the API."""
from tests.chat_helpers import setup_team


def agent_id(client, pid, handle):
    return next(a["id"] for a in client.get(f"/api/projects/{pid}/agents").json() if a["handle"] == handle)


def test_task_saves_with_owner_status_and_project(owner_client):
    pid = setup_team(owner_client)
    se1 = agent_id(owner_client, pid, "se1")
    r = owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "Login page", "owner_agent_id": se1})
    assert r.status_code == 201
    t = r.json()
    assert (t["project_id"], t["owner_agent_id"], t["status"]) == (pid, se1, "todo")


def test_status_moves_through_the_api(owner_client):
    pid = setup_team(owner_client)
    tid = owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "API"}).json()["id"]
    for status in ("in_progress", "in_review", "done", "todo"):
        r = owner_client.patch(f"/api/projects/{pid}/tasks/{tid}", json={"status": status})
        assert r.status_code == 200 and r.json()["status"] == status


def test_bad_status_and_foreign_owner_are_refused(owner_client):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    foreign = owner_client.post(f"/api/projects/{other}/agents", json={"name": "X", "handle": "x"}).json()["id"]
    tid = owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "API"}).json()["id"]
    assert owner_client.patch(f"/api/projects/{pid}/tasks/{tid}", json={"status": "blocked"}).status_code == 422
    r = owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "Y", "owner_agent_id": foreign})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "owner_agent_id"
    assert owner_client.patch(f"/api/projects/{other}/tasks/{tid}", json={"status": "done"}).status_code == 404


def test_owner_can_be_cleared_and_agent_delete_keeps_the_task(owner_client):
    pid = setup_team(owner_client)
    se1 = agent_id(owner_client, pid, "se1")
    tid = owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "T", "owner_agent_id": se1}).json()["id"]
    assert owner_client.delete(f"/api/projects/{pid}/agents/{se1}").status_code == 204
    r = owner_client.patch(f"/api/projects/{pid}/tasks/{tid}", json={"title": "T2"})
    assert r.json()["owner_agent_id"] is None and r.json()["title"] == "T2"
