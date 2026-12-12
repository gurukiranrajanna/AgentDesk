import pytest

from app.models import Message


@pytest.fixture
def project_id(owner_client):
    return owner_client.post("/api/projects", json={"name": "Chat"}).json()["id"]


def seed(app, project_id, n):
    with app.state.db.SessionLocal() as s:
        s.add_all(Message(project_id=project_id, sender_type="user", content=f"m{i}") for i in range(n))
        s.commit()


def test_500_messages_load_latest_page_then_older_pages(owner_client, app, project_id):
    seed(app, project_id, 500)
    first = owner_client.get(f"/api/projects/{project_id}/messages").json()
    assert [m["content"] for m in first["items"][:2]] == ["m499", "m498"]
    assert len(first["items"]) == 50

    seen = [m["content"] for m in first["items"]]
    cursor = first["next_cursor"]
    while cursor is not None:
        page = owner_client.get(f"/api/projects/{project_id}/messages", params={"before": cursor, "limit": 200}).json()
        seen += [m["content"] for m in page["items"]]
        cursor = page["next_cursor"]
    assert seen == [f"m{i}" for i in range(499, -1, -1)]


def test_exact_page_has_no_cursor(owner_client, app, project_id):
    seed(app, project_id, 3)
    page = owner_client.get(f"/api/projects/{project_id}/messages", params={"limit": 3}).json()
    assert len(page["items"]) == 3 and page["next_cursor"] is None


def test_empty_project(owner_client, project_id):
    assert owner_client.get(f"/api/projects/{project_id}/messages").json() == {"items": [], "next_cursor": None}


def test_pages_stay_inside_their_project(owner_client, app, project_id):
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    seed(app, other, 5)
    assert owner_client.get(f"/api/projects/{project_id}/messages").json()["items"] == []


def test_post_message(owner_client, project_id):
    r = owner_client.post(f"/api/projects/{project_id}/messages", json={"content": "hello team"})
    assert r.status_code == 201
    body = r.json()
    assert body["sender_type"] == "user" and body["content"] == "hello team" and body["agent_id"] is None
    items = owner_client.get(f"/api/projects/{project_id}/messages").json()["items"]
    assert items[0]["id"] == body["id"]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"before": 0}, {"before": "x"}])
def test_bad_paging_params(owner_client, project_id, params):
    r = owner_client.get(f"/api/projects/{project_id}/messages", params=params)
    assert r.status_code == 422


def test_empty_message_rejected(owner_client, project_id):
    assert owner_client.post(f"/api/projects/{project_id}/messages", json={"content": "   "}).status_code == 422


def test_unknown_project(owner_client):
    assert owner_client.get("/api/projects/999/messages").status_code == 404
    assert owner_client.post("/api/projects/999/messages", json={"content": "x"}).status_code == 404


def test_needs_sign_in(client):
    assert client.get("/api/projects/1/messages").status_code == 401
