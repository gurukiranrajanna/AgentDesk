"""AD-122 acceptance: all four project actions, duplicate handle rejection and the five starter agents.

Covers AD-12 (projects), AD-13 (agents), AD-14 (starter template).
"""


def test_all_four_project_actions(owner_client):
    c = owner_client
    created = c.post("/api/projects", json={"name": "Shop app"})
    assert created.status_code == 201
    pid = created.json()["id"]

    assert [p["name"] for p in c.get("/api/projects").json()] == ["Shop app"]
    assert c.get(f"/api/projects/{pid}").json()["name"] == "Shop app"

    renamed = c.patch(f"/api/projects/{pid}", json={"name": "Shop"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Shop"

    assert c.delete(f"/api/projects/{pid}").status_code == 204
    assert c.get("/api/projects").json() == []
    assert c.get(f"/api/projects/{pid}").status_code == 404


def test_deleting_a_project_removes_its_agents(owner_client):
    c = owner_client
    pid = c.post("/api/projects", json={"name": "Shop"}).json()["id"]
    c.post(f"/api/projects/{pid}/agents/starter/software-team")
    c.delete(f"/api/projects/{pid}")
    assert c.get(f"/api/projects/{pid}/agents").status_code == 404


def test_duplicate_handle_is_rejected_in_the_standard_format(owner_client):
    c = owner_client
    pid = c.post("/api/projects", json={"name": "Shop"}).json()["id"]
    assert c.post(f"/api/projects/{pid}/agents", json={"name": "CTO", "handle": "cto"}).status_code == 201
    again = c.post(f"/api/projects/{pid}/agents", json={"name": "Other CTO", "handle": "CTO"})
    assert again.status_code == 409
    assert set(again.json()["error"]) >= {"code", "message"}
    assert len(c.get(f"/api/projects/{pid}/agents").json()) == 1


def test_editing_into_a_taken_handle_is_rejected(owner_client):
    c = owner_client
    pid = c.post("/api/projects", json={"name": "Shop"}).json()["id"]
    c.post(f"/api/projects/{pid}/agents", json={"name": "CTO", "handle": "cto"})
    se = c.post(f"/api/projects/{pid}/agents", json={"name": "Dev", "handle": "dev"}).json()
    assert c.patch(f"/api/projects/{pid}/agents/{se['id']}", json={"handle": "cto"}).status_code == 409


def test_starter_template_adds_the_five_agents(owner_client):
    c = owner_client
    pid = c.post("/api/projects", json={"name": "Shop"}).json()["id"]
    added = c.post(f"/api/projects/{pid}/agents/starter/software-team")
    assert added.status_code == 201
    agents = c.get(f"/api/projects/{pid}/agents").json()
    assert sorted(a["handle"] for a in agents) == ["ceo", "cto", "scrum", "se1", "tester"]
    assert all(a["name"] and a["system_prompt"] for a in agents)
    # A second click adds nothing.
    assert c.post(f"/api/projects/{pid}/agents/starter/software-team").json() == []
