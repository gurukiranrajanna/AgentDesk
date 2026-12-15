"""AD-119: list, create, move and read tasks with their runs."""
from tests.chat_helpers import post, setup_team


def new(client, pid, title, **extra):
    return client.post(f"/api/projects/{pid}/tasks", json={"title": title, **extra}).json()["id"]


def test_board_list_is_grouped_by_status_and_filterable(owner_client):
    pid = setup_team(owner_client)
    a, _b, c = new(owner_client, pid, "A"), new(owner_client, pid, "B"), new(owner_client, pid, "C")
    owner_client.patch(f"/api/projects/{pid}/tasks/{a}", json={"status": "done"})
    owner_client.patch(f"/api/projects/{pid}/tasks/{c}", json={"status": "in_progress"})
    board = owner_client.get(f"/api/projects/{pid}/tasks").json()
    assert [(t["title"], t["status"]) for t in board] == [("B", "todo"), ("C", "in_progress"), ("A", "done")]
    done = owner_client.get(f"/api/projects/{pid}/tasks", params={"status": "done"}).json()
    assert [t["id"] for t in done] == [a]
    assert owner_client.get(f"/api/projects/{pid}/tasks", params={"status": "nope"}).status_code == 422


def test_moving_a_task_shows_on_the_board(owner_client):
    pid = setup_team(owner_client)
    tid = new(owner_client, pid, "Ship")
    owner_client.patch(f"/api/projects/{pid}/tasks/{tid}", json={"status": "in_review"})
    board = owner_client.get(f"/api/projects/{pid}/tasks", params={"status": "in_review"}).json()
    assert [t["id"] for t in board] == [tid]


def test_task_detail_lists_runs_from_messages_about_it(owner_client, stub):
    pid = setup_team(owner_client)
    tid = new(owner_client, pid, "API design")
    stub.script("@cto over to you", "Done.")
    r = owner_client.post(f"/api/projects/{pid}/messages", json={"content": "@ceo start", "task_id": tid})
    assert r.status_code == 201 and r.json()["task_id"] == tid
    post(owner_client, pid, "@ceo unrelated")

    detail = owner_client.get(f"/api/projects/{pid}/tasks/{tid}").json()
    assert detail["title"] == "API design"
    assert len(detail["runs"]) == 2 and all(run["task_id"] == tid for run in detail["runs"])


def test_message_task_must_be_in_the_project(owner_client):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    foreign = new(owner_client, other, "X")
    r = owner_client.post(f"/api/projects/{pid}/messages", json={"content": "@ceo hi", "task_id": foreign})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "task_id"
    assert owner_client.get(f"/api/projects/{pid}/tasks/{foreign}").status_code == 404
