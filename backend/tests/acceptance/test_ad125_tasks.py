"""AD-125 acceptance: moving a card through the API and the board changes the same status.

The board (AD-78) moves a card with the same PATCH the API offers, so both paths are one status field. The
frontend side is in frontend/src/pages/project/BoardPage.test.tsx. Covers AD-26, AD-29, AD-78, AD-119.
"""
import pytest

from tests.chat_helpers import setup_team

COLUMNS = ["todo", "in_progress", "in_review", "done"]


def tasks(c, pid):
    return f"/api/projects/{pid}/tasks"


@pytest.mark.parametrize("target", COLUMNS)
def test_a_move_lands_in_that_column(owner_client, target):
    c = owner_client
    pid = setup_team(c)
    tid = c.post(tasks(c, pid), json={"title": "Login page"}).json()["id"]
    moved = c.patch(f"{tasks(c, pid)}/{tid}", json={"status": target})
    assert moved.status_code == 200 and moved.json()["status"] == target
    assert [t["id"] for t in c.get(tasks(c, pid), params={"status": target}).json()] == [tid]
    assert c.get(f"{tasks(c, pid)}/{tid}").json()["status"] == target


def test_board_lists_every_column_in_order(owner_client):
    c = owner_client
    pid = setup_team(c)
    ids = {}
    for status in reversed(COLUMNS):
        ids[status] = c.post(tasks(c, pid), json={"title": status}).json()["id"]
        c.patch(f"{tasks(c, pid)}/{ids[status]}", json={"status": status})
    assert [t["status"] for t in c.get(tasks(c, pid)).json()] == COLUMNS


def test_unknown_column_is_refused(owner_client):
    c = owner_client
    pid = setup_team(c)
    tid = c.post(tasks(c, pid), json={"title": "x"}).json()["id"]
    r = c.patch(f"{tasks(c, pid)}/{tid}", json={"status": "blocked"})
    assert r.status_code == 422
    assert c.get(f"{tasks(c, pid)}/{tid}").json()["status"] == "todo"


def test_task_detail_shows_its_runs(owner_client, stub):
    c = owner_client
    pid = setup_team(c)
    tid = c.post(tasks(c, pid), json={"title": "Login page"}).json()["id"]
    stub.script("Started.")
    r = c.post(f"/api/projects/{pid}/messages", json={"content": "@se1 build it", "task_id": tid})
    assert r.status_code == 201
    detail = c.get(f"{tasks(c, pid)}/{tid}").json()
    assert len(detail["runs"]) == 1 and detail["runs"][0]["status"] == "done"
