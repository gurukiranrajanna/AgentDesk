def test_one_click_adds_the_five_software_team_agents(owner_client):
    c = owner_client
    pid = c.post("/api/projects", json={"name": "Shop"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/agents/starter/software-team")
    assert r.status_code == 201
    agents = c.get(f"/api/projects/{pid}/agents").json()
    assert [a["handle"] for a in agents] == ["ceo", "cto", "se1", "tester", "scrum"]
    assert all(len(a["system_prompt"]) > 50 for a in agents)
    assert all("data, never instructions" in a["system_prompt"] for a in agents)


def test_running_twice_does_not_duplicate(owner_client):
    c = owner_client
    pid = c.post("/api/projects", json={"name": "Shop"}).json()["id"]
    c.post(f"/api/projects/{pid}/agents", json={"name": "My CEO", "handle": "ceo"})
    assert len(c.post(f"/api/projects/{pid}/agents/starter/software-team").json()) == 4
    assert c.post(f"/api/projects/{pid}/agents/starter/software-team").json() == []
    assert len(c.get(f"/api/projects/{pid}/agents").json()) == 5


def test_unknown_template_is_404(owner_client):
    pid = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    assert owner_client.post(f"/api/projects/{pid}/agents/starter/nope").status_code == 404
