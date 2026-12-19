"""AD-42: summoning an agent from another project follows that project's rules. A summon without
permission is refused, says so in chat, and never runs."""
import pytest
from fastapi.testclient import TestClient

from tests.chat_helpers import KEY, messages, post, runs

PEOPLE = {
    "admin": {"email": "ada@example.com", "password": "ada has a long password"},
    "member": {"email": "max@example.com", "password": "max has a long password"},
}


def _join(app, owner_client, role: str) -> TestClient:
    creds = PEOPLE[role]
    token = owner_client.post("/api/workspace/invites", json={"email": creds["email"], "role": role}).json()["token"]
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    r = c.post("/api/auth/signup", json={**creds, "invite_token": token})
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


@pytest.fixture
def team(app, owner_client):
    admin, member = _join(app, owner_client, "admin"), _join(app, owner_client, "member")
    with admin, member:
        yield {"owner": owner_client, "admin": admin, "member": member}


@pytest.fixture
def projects(owner_client):
    """Shop (where people chat) and Legal (whose @counsel gets summoned), with a key."""
    shop = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    legal = owner_client.post("/api/projects", json={"name": "Legal"}).json()["id"]
    owner_client.post(f"/api/projects/{legal}/agents", json={"name": "Counsel", "handle": "counsel", "colour": "#224466"})
    owner_client.post("/api/keys", json={"api_key": KEY})
    return {"shop": shop, "legal": legal}


def set_summons(client, pid, policy):
    return client.patch(f"/api/projects/{pid}", json={"summons": policy})


def test_projects_let_anyone_summon_by_default(team, projects, stub):
    assert team["owner"].get(f"/api/projects/{projects['legal']}").json()["summons"] == "anyone"
    stub.script("Looks fine.")
    post(team["member"], projects["shop"], "@legal/counsel can we use this font?")
    assert [r["status"] for r in runs(team["owner"], projects["shop"])] == ["done"]


def test_off_refuses_every_summon(team, projects, stub):
    assert set_summons(team["owner"], projects["legal"], "off").status_code == 200
    post(team["owner"], projects["shop"], "@legal/counsel can we use this font?")
    assert runs(team["owner"], projects["shop"]) == []
    last = messages(team["owner"], projects["shop"])[-1]
    assert last["sender_type"] == "system"
    assert last["content"] == "Legal doesn't let other projects summon its agents, so @legal/counsel didn't run."


def test_managers_only_refuses_a_member(team, projects, stub):
    set_summons(team["owner"], projects["legal"], "managers")
    post(team["member"], projects["shop"], "@legal/counsel can we use this font?")
    assert runs(team["owner"], projects["shop"]) == []
    assert "Only owners and admins can summon agents from Legal" in messages(team["owner"], projects["shop"])[-1]["content"]


@pytest.mark.parametrize("who", ["owner", "admin"])
def test_managers_only_lets_owners_and_admins(team, projects, stub, who):
    set_summons(team["owner"], projects["legal"], "managers")
    stub.script("Looks fine.")
    post(team[who], projects["shop"], "@legal/counsel can we use this font?")
    assert [r["status"] for r in runs(team["owner"], projects["shop"])] == ["done"]


def test_an_agent_cannot_summon_more_than_the_person_who_asked(team, projects, stub, owner_client):
    """A member asks Shop's agent, which hands off to Legal. The member's role is what counts."""
    owner_client.post(f"/api/projects/{projects['shop']}/agents", json={"name": "PM", "handle": "pm", "colour": "#446688"})
    set_summons(team["owner"], projects["legal"], "managers")
    stub.script("@legal/counsel please check the font licence")
    post(team["member"], projects["shop"], "@pm is this font ok?")
    assert len(runs(team["owner"], projects["shop"])) == 1  # only @pm ran
    assert "Only owners and admins can summon agents from Legal" in messages(team["owner"], projects["shop"])[-1]["content"]


def test_inside_its_own_project_the_rule_does_not_apply(team, projects, stub):
    set_summons(team["owner"], projects["legal"], "off")
    stub.script("Sure.")
    post(team["member"], projects["legal"], "@counsel and @legal/counsel, a question")
    assert len(runs(team["owner"], projects["legal"])) == 1


def test_only_owners_and_admins_change_the_rule(team, projects):
    r = set_summons(team["member"], projects["legal"], "off")
    assert r.status_code == 403
    assert set_summons(team["admin"], projects["legal"], "off").status_code == 200
    assert set_summons(team["owner"], projects["legal"], "nobody").status_code == 422


def test_messages_record_who_posted(team, projects, stub):
    stub.script("ok")
    sent = post(team["member"], projects["shop"], "hello")
    ids = {m["email"]: m["user_id"] for m in team["owner"].get("/api/workspace").json()["members"]}
    assert sent["user_id"] == ids["max@example.com"]
