"""AD-41: @project/agent resolves to the right agent in another project of the same workspace."""
from sqlalchemy.orm import Session

from app.chat.routing import AgentTarget, UnknownTarget, route
from app.models import Project
from tests.chat_helpers import KEY, post, runs


def make_project(client, name, *handles):
    pid = client.post("/api/projects", json={"name": name}).json()["id"]
    for h in handles:
        r = client.post(f"/api/projects/{pid}/agents", json={"name": h.title(), "handle": h, "colour": "#336699"})
        assert r.status_code == 201, r.text
    return pid


def test_handle_resolves_to_the_agent_in_the_other_project(owner_client, stub):
    shop = make_project(owner_client, "Shop", "cto")
    site = make_project(owner_client, "Marketing Site", "cto", "writer")
    owner_client.post("/api/keys", json={"api_key": KEY})
    stub.script("Copy is ready.")
    post(owner_client, shop, "@marketing-site/writer we need launch copy")
    (run,) = runs(owner_client, shop)
    writer = next(a for a in owner_client.get(f"/api/projects/{site}/agents").json() if a["handle"] == "writer")
    assert run["agent_id"] == writer["id"]


def test_same_handle_in_two_projects_goes_to_the_named_one(owner_client, session: Session):
    shop = make_project(owner_client, "Shop", "cto")
    site = make_project(owner_client, "Site", "cto")
    project = session.get(Project, shop)
    (local, remote) = route(session, project, "@cto and @site/cto")
    assert isinstance(local, AgentTarget) and local.agent.project_id == shop
    assert isinstance(remote, AgentTarget) and remote.agent.project_id == site


def test_own_slug_means_own_project(owner_client, session: Session):
    shop = make_project(owner_client, "Shop", "cto")
    (target,) = route(session, session.get(Project, shop), "@shop/cto")
    assert isinstance(target, AgentTarget) and target.agent.project_id == shop


def test_unknown_project_and_agent_are_named(owner_client, session: Session):
    shop = make_project(owner_client, "Shop", "cto")
    make_project(owner_client, "Site", "cto")
    project = session.get(Project, shop)
    (no_project, no_agent) = route(session, project, "@blog/cto @site/designer")
    assert isinstance(no_project, UnknownTarget)
    assert "No project in this workspace is called blog" in no_project.reason
    assert isinstance(no_agent, UnknownTarget)
    assert "No agent in Site is called @designer" in no_agent.reason


def test_two_projects_with_one_slug_is_reported_not_guessed(owner_client, session: Session):
    shop = make_project(owner_client, "Shop", "cto")
    make_project(owner_client, "Blog", "cto")
    make_project(owner_client, "blog!", "cto")
    (target,) = route(session, session.get(Project, shop), "@blog/cto")
    assert isinstance(target, UnknownTarget)
    assert '"Blog" and "blog!"' in target.reason


def test_projects_show_their_slug(owner_client):
    pid = make_project(owner_client, "Marketing Site")
    assert owner_client.get(f"/api/projects/{pid}").json()["slug"] == "marketing-site"


def test_directory_lists_agents_across_projects(owner_client):
    make_project(owner_client, "Shop", "cto", "tester")
    make_project(owner_client, "Marketing Site", "writer")
    agents = owner_client.get("/api/agents").json()
    assert [a["mention"] for a in agents] == ["@marketing-site/writer", "@shop/cto", "@shop/tester"]
    assert agents[0]["project_name"] == "Marketing Site"


def test_directory_filters_by_text(owner_client):
    make_project(owner_client, "Shop", "cto", "tester")
    make_project(owner_client, "Marketing Site", "writer")
    assert [a["mention"] for a in owner_client.get("/api/agents", params={"q": "@shop/t"}).json()] == ["@shop/tester"]
    assert [a["mention"] for a in owner_client.get("/api/agents", params={"q": "market"}).json()] == [
        "@marketing-site/writer"
    ]
    assert len(owner_client.get("/api/agents", params={"limit": 1}).json()) == 1


def test_directory_needs_sign_in(client):
    assert client.get("/api/agents").status_code == 401
