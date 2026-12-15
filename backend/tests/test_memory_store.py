"""AD-24: a stored fact shows up in the next agent prompt."""
from app.memory import remember_lines
from tests.chat_helpers import post, setup_team


def test_remember_lines_are_found_outside_code():
    text = "Sure.\nRemember: the API is REST, not GraphQL.\n```\nremember: not this\n```\nREMEMBER:  deploy on Fridays "
    assert remember_lines(text) == ["the API is REST, not GraphQL.", "deploy on Fridays"]


def test_fact_added_through_the_api_is_in_the_next_prompt(owner_client, stub):
    pid = setup_team(owner_client)
    r = owner_client.post(f"/api/projects/{pid}/memory", json={"content": "The brand colour is teal."})
    assert r.status_code == 201
    post(owner_client, pid, "@ceo what colour?")
    assert "- The brand colour is teal." in stub.requests[-1].system


def test_duplicate_fact_is_refused(owner_client):
    pid = setup_team(owner_client)
    owner_client.post(f"/api/projects/{pid}/memory", json={"content": "x"})
    assert owner_client.post(f"/api/projects/{pid}/memory", json={"content": "x"}).status_code == 409


def test_owner_and_agent_remember_lines_are_saved_and_used(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Noted.\nRemember: launch is on March 3.")
    post(owner_client, pid, "@ceo note this\nRemember: we use Postgres in V2.")
    facts = [f["content"] for f in owner_client.get(f"/api/projects/{pid}/memory").json()]
    assert facts == ["launch is on March 3.", "we use Postgres in V2."]  # newest first

    post(owner_client, pid, "@cto anything to know?")
    system = stub.requests[-1].system
    assert system.index("we use Postgres in V2.") < system.index("launch is on March 3.")


def test_memory_is_per_project_and_can_be_forgotten(owner_client, stub):
    a = setup_team(owner_client)
    b = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    owner_client.post(f"/api/projects/{b}/agents/starter/software-team")
    fid = owner_client.post(f"/api/projects/{a}/memory", json={"content": "only for A"}).json()["id"]
    assert owner_client.get(f"/api/projects/{b}/memory").json() == []
    assert owner_client.delete(f"/api/projects/{b}/memory/{fid}").status_code == 404

    post(owner_client, b, "@ceo hi")
    assert "only for A" not in stub.requests[-1].system
    assert owner_client.delete(f"/api/projects/{a}/memory/{fid}").status_code == 204
    post(owner_client, a, "@ceo hi")
    assert "only for A" not in stub.requests[-1].system


def test_empty_memory_still_explains_how_to_remember(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@ceo hi")
    assert "Remember:" in stub.requests[-1].system
