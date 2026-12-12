"""AD-93: create, save edits as versions, list versions and list a project's artifacts."""
from tests.chat_helpers import setup_team


def base(pid):
    return f"/api/projects/{pid}/artifacts"


def test_create_then_edit_keeps_earlier_versions(owner_client):
    pid = setup_team(owner_client)
    r = owner_client.post(base(pid), json={"title": "API spec", "content": "v1 text"})
    assert r.status_code == 201
    art = r.json()
    assert (art["state"], art["current_version_number"], art["content"]) == ("draft", 1, "v1 text")

    r = owner_client.post(f"{base(pid)}/{art['id']}/versions", json={"content": "v2 text"})
    assert r.status_code == 201 and r.json()["version_number"] == 2

    versions = owner_client.get(f"{base(pid)}/{art['id']}/versions").json()
    assert [(v["version_number"], v["content"]) for v in versions] == [(2, "v2 text"), (1, "v1 text")]
    assert owner_client.get(f"{base(pid)}/{art['id']}/versions/1").json()["content"] == "v1 text"
    assert owner_client.get(f"{base(pid)}/{art['id']}").json()["content"] == "v2 text"
    assert owner_client.get(f"{base(pid)}/{art['id']}/versions/9").status_code == 404


def test_project_list_shows_each_artifacts_state(owner_client, app):
    pid = setup_team(owner_client)
    a = owner_client.post(base(pid), json={"title": "A"}).json()["id"]
    owner_client.post(base(pid), json={"title": "B", "kind": "code"})
    from app.models import Artifact
    with app.state.db.SessionLocal() as s:
        s.get(Artifact, a).state = "reviewed"
        s.commit()
    listed = {x["title"]: (x["kind"], x["state"]) for x in owner_client.get(base(pid)).json()}
    assert listed == {"A": ("doc", "reviewed"), "B": ("code", "draft")}
    only = owner_client.get(base(pid), params={"state": "reviewed"}).json()
    assert [x["title"] for x in only] == ["A"]


def test_an_edit_sends_the_artifact_back_to_draft(owner_client, app):
    pid = setup_team(owner_client)
    a = owner_client.post(base(pid), json={"title": "A"}).json()["id"]
    from app.models import Artifact
    with app.state.db.SessionLocal() as s:
        s.get(Artifact, a).state = "approved"
        s.commit()
    owner_client.post(f"{base(pid)}/{a}/versions", json={"content": "changed"})
    assert owner_client.get(f"{base(pid)}/{a}").json()["state"] == "draft"


def test_artifacts_show_on_their_task(owner_client):
    pid = setup_team(owner_client)
    tid = owner_client.post(f"/api/projects/{pid}/tasks", json={"title": "Docs"}).json()["id"]
    owner_client.post(base(pid), json={"title": "README", "task_id": tid})
    owner_client.post(base(pid), json={"title": "Other"})
    detail = owner_client.get(f"/api/projects/{pid}/tasks/{tid}").json()
    assert [a["title"] for a in detail["artifacts"]] == ["README"]
    filtered = owner_client.get(base(pid), params={"task_id": tid}).json()
    assert [a["title"] for a in filtered] == ["README"]


def test_artifacts_stay_in_their_project(owner_client):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    a = owner_client.post(base(pid), json={"title": "A"}).json()["id"]
    assert owner_client.get(f"{base(other)}/{a}").status_code == 404
    foreign_task = owner_client.post(f"/api/projects/{other}/tasks", json={"title": "T"}).json()["id"]
    r = owner_client.post(base(pid), json={"title": "B", "task_id": foreign_task})
    assert r.status_code == 422
