"""AD-43: a summoned agent gets the summon request and nothing more from the other project, and its reply
lands in the thread that summoned it."""
import pytest

from tests.chat_helpers import KEY, messages, post, runs


@pytest.fixture
def projects(owner_client):
    shop = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    legal = owner_client.post("/api/projects", json={"name": "Legal"}).json()["id"]
    for pid, name, handle in ((shop, "PM", "pm"), (legal, "Counsel", "counsel")):
        r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": name, "handle": handle, "colour": "#224466"})
        assert r.status_code == 201
    owner_client.post("/api/keys", json={"api_key": KEY})
    return {"shop": shop, "legal": legal}


def test_context_is_limited_to_the_summon_request(owner_client, projects, stub):
    stub.script("Noted.", "The clause is fine.")
    post(owner_client, projects["shop"], "@pm our supplier code is BLUE-4471, keep it quiet")
    post(owner_client, projects["shop"], "@legal/counsel is clause 7 of the supplier contract ok?")
    request = stub.requests[-1]
    assert len(request.turns) == 1
    (turn,) = request.turns
    assert turn.role == "user"
    assert turn.content == "The owner in Shop asks:\n\n@legal/counsel is clause 7 of the supplier contract ok?"
    everything = request.system + turn.content
    assert "BLUE-4471" not in everything
    assert 'You are Counsel (@counsel) in the AgentDesk project "Legal".' in request.system
    assert 'summoned into the project "Shop"' in request.system


def test_task_documents_stay_in_their_project(owner_client, projects, stub):
    task = owner_client.post(f"/api/projects/{projects['shop']}/tasks", json={"title": "Pricing"}).json()
    owner_client.post(
        f"/api/projects/{projects['shop']}/artifacts",
        json={"title": "Price list", "task_id": task["id"], "content": "Wholesale price 3.10"},
    )
    stub.script("ok", "ok")
    owner_client.post(
        f"/api/projects/{projects['shop']}/messages", json={"content": "@pm and @legal/counsel thoughts?", "task_id": task["id"]}
    )
    pm_request, counsel_request = stub.requests
    assert "Wholesale price 3.10" in pm_request.turns[-1].content  # the project's own agent still gets it
    assert "Wholesale price 3.10" not in counsel_request.turns[-1].content


def test_reply_lands_in_the_thread_that_summoned(owner_client, projects, stub):
    stub.script("The clause is fine.")
    post(owner_client, projects["shop"], "@legal/counsel is clause 7 ok?")
    last = messages(owner_client, projects["shop"])[-1]
    assert last["content"] == "The clause is fine."
    counsel = owner_client.get(f"/api/projects/{projects['legal']}/agents").json()[0]
    assert last["agent_id"] == counsel["id"]
    assert messages(owner_client, projects["legal"]) == []
    (run,) = runs(owner_client, projects["shop"])
    assert run["reply_message_id"] == last["id"]


def test_the_projects_own_agents_see_the_summoned_reply_by_its_full_name(owner_client, projects, stub):
    stub.script("The clause is fine.", "Thanks.")
    post(owner_client, projects["shop"], "@legal/counsel is clause 7 ok?")
    post(owner_client, projects["shop"], "@pm what did legal say?")
    assert "@legal/counsel: The clause is fine." in stub.requests[-1].turns[-1].content


def test_a_failed_summon_is_reported_where_it_was_asked(owner_client, projects, stub):
    key = owner_client.get("/api/keys").json()[0]["id"]
    owner_client.delete(f"/api/keys/{key}")
    post(owner_client, projects["shop"], "@legal/counsel is clause 7 ok?")
    last = messages(owner_client, projects["shop"])[-1]
    assert last["sender_type"] == "system"
    assert last["content"].startswith("@legal/counsel could not reply:")


def test_an_approval_asked_by_a_summoned_agent_shows_in_the_thread(owner_client, projects, stub):
    stub.script("I need sign-off first.\nApproval needed: send the contract to the supplier")
    post(owner_client, projects["shop"], "@legal/counsel send it?")
    last = messages(owner_client, projects["shop"])[-1]
    assert last["content"] == "@legal/counsel asks for your approval: send the contract to the supplier"
    assert last["approval_id"] is not None
