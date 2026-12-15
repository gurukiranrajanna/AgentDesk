def test_create_list_rename_delete(owner_client):
    c = owner_client
    r = c.post("/api/projects", json={"name": "Shop", "description": "Online shop"})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert [p["name"] for p in c.get("/api/projects").json()] == ["Shop"]

    r = c.patch(f"/api/projects/{pid}", json={"name": "Shop v2"})
    assert r.status_code == 200 and r.json()["name"] == "Shop v2"
    assert r.json()["description"] == "Online shop"

    assert c.delete(f"/api/projects/{pid}").status_code == 204
    assert c.get("/api/projects").json() == []


def test_missing_project_is_404(owner_client):
    r = owner_client.patch("/api/projects/999", json={"name": "x"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_projects_need_sign_in(client):
    assert client.get("/api/projects").status_code == 401
