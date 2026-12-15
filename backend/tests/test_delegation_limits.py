from tests.chat_helpers import messages, post, runs, setup_team


def ping_pong(request):
    """Whoever is asked hands straight back to the other one."""
    me = "cto" if "(@cto)" in request.system else "se1"
    return "@se1 over to you" if me == "cto" else "@cto back to you"


def test_handoff_runs_the_next_agent(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("@se1 please build the login form", "Built it.")
    sent = post(owner_client, pid, "@cto we need a login page")
    log = [m["content"] for m in messages(owner_client, pid)]
    assert log[-2:] == ["@se1 please build the login form", "Built it."]
    depths = sorted(r["depth"] for r in runs(owner_client, pid))
    assert depths == [0, 1]
    # The handoff run starts from the CTO's reply, not the owner's message.
    handoff = next(r for r in runs(owner_client, pid) if r["depth"] == 1)
    assert handoff["message_id"] != sent["id"]


def test_loop_stops_at_depth_3_with_a_visible_message(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script(*[ping_pong] * 10)
    post(owner_client, pid, "@cto start")
    assert sorted(r["depth"] for r in runs(owner_client, pid)) == [0, 1, 2, 3]
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system"
    assert "handoffs stop at depth 3" in last["content"]


def test_step_cap_per_owner_message(owner_client, stub, app, settings):
    app.state.settings = settings.model_copy(update={"max_steps_per_message": 3})
    pid = setup_team(owner_client)
    stub.script(*["@tester check this"] * 10)
    post(owner_client, pid, "@ceo @cto @se1 @scrum go")
    assert len(runs(owner_client, pid)) == 3
    assert messages(owner_client, pid)[-1]["content"].startswith("Stopped after 3 agent steps")


def test_passing_mention_is_not_a_handoff(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("I agree with what @se1 said earlier.")
    post(owner_client, pid, "@cto thoughts?")
    assert len(runs(owner_client, pid)) == 1


def test_agent_cannot_hand_off_to_itself(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("@cto note to self")
    post(owner_client, pid, "@cto hi")
    assert len(runs(owner_client, pid)) == 1


def test_unknown_handoff_is_reported(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("@designer make it pretty")
    post(owner_client, pid, "@cto hi")
    assert "@designer" in messages(owner_client, pid)[-1]["content"]


def test_a_new_owner_message_gets_a_fresh_budget(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script(*[ping_pong] * 4)
    post(owner_client, pid, "@cto start")
    stub.script(*[ping_pong] * 4)
    post(owner_client, pid, "@cto again")
    assert len(runs(owner_client, pid, limit=200)) == 8
