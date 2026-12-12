import pytest


@pytest.fixture
def pid(owner_client):
    return owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]


def test_create_and_edit_agent(owner_client, pid):
    c = owner_client
    r = c.post(f"/api/projects/{pid}/agents", json={"name": "CEO", "handle": "@CEO", "colour": "#FFAA00", "system_prompt": "Lead."})
    assert r.status_code == 201
    agent = r.json()
    assert agent["handle"] == "ceo"
    r = c.patch(f"/api/projects/{pid}/agents/{agent['id']}", json={"system_prompt": "Lead the team."})
    assert r.json()["system_prompt"] == "Lead the team."
    assert [a["handle"] for a in c.get(f"/api/projects/{pid}/agents").json()] == ["ceo"]


def test_duplicate_handle_is_rejected(owner_client, pid):
    c = owner_client
    c.post(f"/api/projects/{pid}/agents", json={"name": "CEO", "handle": "ceo"})
    r = c.post(f"/api/projects/{pid}/agents", json={"name": "Chief", "handle": "ceo"})
    assert r.status_code == 409
    assert r.json()["error"]["details"][0]["field"] == "handle"


def test_rename_to_a_taken_handle_is_rejected(owner_client, pid):
    c = owner_client
    c.post(f"/api/projects/{pid}/agents", json={"name": "CEO", "handle": "ceo"})
    cto = c.post(f"/api/projects/{pid}/agents", json={"name": "CTO", "handle": "cto"}).json()
    assert c.patch(f"/api/projects/{pid}/agents/{cto['id']}", json={"handle": "ceo"}).status_code == 409


def test_same_handle_in_another_project_is_fine(owner_client, pid):
    other = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    owner_client.post(f"/api/projects/{pid}/agents", json={"name": "CEO", "handle": "ceo"})
    assert owner_client.post(f"/api/projects/{other}/agents", json={"name": "CEO", "handle": "ceo"}).status_code == 201


@pytest.mark.parametrize("handle", ["flow", "has space", "1abc", "a" * 40, ""])
def test_bad_or_reserved_handles_are_refused(owner_client, pid, handle):
    r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": "X", "handle": handle})
    assert r.status_code == 422


def test_bad_colour_is_refused(owner_client, pid):
    r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": "X", "handle": "x", "colour": "red"})
    assert r.status_code == 422


def test_agent_from_another_project_is_not_found(owner_client, pid):
    other = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    a = owner_client.post(f"/api/projects/{other}/agents", json={"name": "CEO", "handle": "ceo"}).json()
    assert owner_client.get(f"/api/projects/{pid}/agents/{a['id']}").status_code == 404
