"""Shared setup for chat tests: a project with the starter team and a key."""
KEY = "sk-ant-api03-chat-test-key-9f3a"


def setup_team(client, *, with_key=True) -> int:
    project_id = client.post("/api/projects", json={"name": "Website"}).json()["id"]
    client.post(f"/api/projects/{project_id}/agents/starter/software-team")
    if with_key:
        client.post("/api/keys", json={"api_key": KEY})
    return project_id


def post(client, project_id, content):
    r = client.post(f"/api/projects/{project_id}/messages", json={"content": content})
    assert r.status_code == 201, r.text
    return r.json()


def messages(client, project_id):
    """Oldest first, for easy reading in tests."""
    items = client.get(f"/api/projects/{project_id}/messages", params={"limit": 200}).json()["items"]
    return list(reversed(items))


def runs(client, project_id, **params):
    return client.get(f"/api/projects/{project_id}/runs", params=params).json()
