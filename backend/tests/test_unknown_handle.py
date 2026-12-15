from tests.chat_helpers import messages, post, runs, setup_team


def test_unknown_handle_gets_a_reply_naming_it(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@designer can you mock this up?")
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system"
    assert "@designer" in last["content"]
    assert "Agents here: @ceo, @cto, @se1, @tester, @scrum." in last["content"]
    assert runs(owner_client, pid) == [] and stub.requests == []


def test_known_agents_still_run_beside_unknown_ones(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("On it.")
    post(owner_client, pid, "@ghost and @cto, start please")
    log = messages(owner_client, pid)
    assert "@ghost" in log[1]["content"] and log[1]["sender_type"] == "system"
    assert log[2]["content"] == "On it." and log[2]["sender_type"] == "agent"


def test_several_unknown_handles_in_one_reply(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@a1 @b2 @nowhere/cto")
    system = [m for m in messages(owner_client, pid) if m["sender_type"] == "system"]
    assert len(system) == 1
    for name in ("@a1", "@b2", "nowhere"):
        assert name in system[0]["content"]


def test_project_without_agents(owner_client, stub):
    pid = owner_client.post("/api/projects", json={"name": "Empty"}).json()["id"]
    post(owner_client, pid, "@cto hello")
    assert messages(owner_client, pid)[-1]["content"].endswith("This project has no agents yet.")
