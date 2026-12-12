"""AD-120: list the flows a project can run, with each flow's @flow handle and inputs."""
import httpx
import pytest

from tests.chat_helpers import messages, post, setup_team
from tests.flow_helpers import HOST, FakeN8n, flow_settings

URL = f"https://{HOST}/webhook/create-issue"
ISSUE = {
    "name": "create-issue",
    "webhook_url": URL,
    "description": "Open an issue in the tracker.",
    "inputs": [{"name": "title", "description": "Issue title"}, {"name": "body", "required": False}],
    "needs_approval": False,
}


@pytest.fixture
def settings(settings):  # noqa: F811
    return flow_settings(settings)


def flows_url(pid):
    return f"/api/projects/{pid}/flows"


def test_create_and_list_with_handle_and_inputs(owner_client):
    pid = setup_team(owner_client)
    r = owner_client.post(flows_url(pid), json=ISSUE)
    assert r.status_code == 201, r.text
    listed = owner_client.get(flows_url(pid)).json()
    assert [f["handle"] for f in listed] == ["@flow:create-issue"]
    assert listed[0]["inputs"] == [
        {"name": "title", "description": "Issue title", "required": True},
        {"name": "body", "description": "", "required": False},
    ]
    assert listed[0]["runnable"] is True


def test_list_shows_only_runnable_flows_of_this_project(owner_client, app):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    owner_client.post(flows_url(pid), json=ISSUE)
    owner_client.post(flows_url(pid), json={**ISSUE, "name": "standup", "enabled": False})
    owner_client.post(flows_url(other), json={**ISSUE, "name": "elsewhere"})

    # A flow whose host was later taken off the allowlist can't run either.
    from app.models import Flow
    with app.state.db.SessionLocal() as db:
        db.add(Flow(project_id=pid, name="old", webhook_url="https://gone.example.com/w"))
        db.commit()

    assert [f["name"] for f in owner_client.get(flows_url(pid)).json()] == ["create-issue"]
    every = owner_client.get(flows_url(pid), params={"include_unavailable": True}).json()
    assert {f["name"]: f["problem"] for f in every if not f["runnable"]}.keys() == {"standup", "old"}


def test_non_allowlisted_url_is_refused(owner_client):
    pid = setup_team(owner_client)
    r = owner_client.post(flows_url(pid), json={**ISSUE, "webhook_url": "https://evil.example.com/w"})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "webhook_url"


def test_duplicate_name_conflicts(owner_client):
    pid = setup_team(owner_client)
    owner_client.post(flows_url(pid), json=ISSUE)
    assert owner_client.post(flows_url(pid), json=ISSUE).status_code == 409


@pytest.mark.parametrize("name", ["Create", "-x", "a b", "x" * 41])
def test_bad_names_are_refused(owner_client, name):
    pid = setup_team(owner_client)
    assert owner_client.post(flows_url(pid), json={**ISSUE, "name": name}).status_code == 422


def test_turn_off_edit_and_delete(owner_client):
    pid = setup_team(owner_client)
    fid = owner_client.post(flows_url(pid), json=ISSUE).json()["id"]
    r = owner_client.patch(f"{flows_url(pid)}/{fid}", json={"enabled": False, "description": "Paused"})
    assert r.json()["enabled"] is False and r.json()["problem"] == "Turned off."
    assert owner_client.get(flows_url(pid)).json() == []
    assert owner_client.delete(f"{flows_url(pid)}/{fid}").status_code == 204
    assert owner_client.get(f"{flows_url(pid)}/{fid}").status_code == 404


def test_flow_from_another_project_is_not_found(owner_client):
    pid = setup_team(owner_client)
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    fid = owner_client.post(flows_url(pid), json=ISSUE).json()["id"]
    assert owner_client.get(f"{flows_url(other)}/{fid}").status_code == 404


def test_inputs_are_read_from_the_message(owner_client, app):
    n8n = FakeN8n()
    app.state.flow_transport = n8n.transport
    pid = setup_team(owner_client)
    owner_client.post(flows_url(pid), json=ISSUE)
    post(owner_client, pid, "@flow:create-issue\ntitle: Login button is broken\nbody: Safari only")
    assert n8n.payload()["inputs"] == {"title": "Login button is broken", "body": "Safari only"}


def test_missing_required_input_is_explained(owner_client, app):
    n8n = FakeN8n()
    app.state.flow_transport = n8n.transport
    pid = setup_team(owner_client)
    owner_client.post(flows_url(pid), json=ISSUE)
    post(owner_client, pid, "@flow:create-issue please")
    assert "it needs title" in messages(owner_client, pid)[-1]["content"]
    assert n8n.calls == []
