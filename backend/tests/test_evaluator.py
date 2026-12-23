"""AD-160: a reviewer agent checks another agent's reply before the owner reads it."""
from app.runners import RunnerError, Usage
from app.runners.stub import StubRunner
from tests.chat_helpers import messages, post, runs, setup_team
from tests.slack_helpers import join


def agent_id(client, pid, handle):
    return next(a["id"] for a in client.get(f"/api/projects/{pid}/agents").json() if a["handle"] == handle)


def reviewer(client, pid, handle="tester"):
    r = client.patch(f"/api/projects/{pid}", json={"evaluator_agent_id": agent_id(client, pid, handle) if handle else None})
    assert r.status_code == 200, r.text
    return r.json()


def replies(client, pid):
    return [m for m in messages(client, pid) if m["sender_type"] == "agent"]


def test_off_by_default_and_nothing_changes(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Plan: build the form, then test it.")
    post(owner_client, pid, "@cto plan the login form")
    assert len(stub.requests) == 1  # no second model call
    [reply] = replies(owner_client, pid)
    assert reply["evaluation"] is None
    assert owner_client.get(f"/api/projects/{pid}").json()["evaluator_agent_id"] is None


def test_the_reviewer_leaves_a_verdict_on_the_reply(owner_client, stub):
    pid = setup_team(owner_client)
    assert reviewer(owner_client, pid)["evaluator_agent_id"] == agent_id(owner_client, pid, "tester")
    stub.script("Plan: build the form.", "VERDICT: CONCERN\nIt never says how the form is tested.")
    post(owner_client, pid, "@cto plan the login form")

    [reply] = replies(owner_client, pid)
    assert reply["content"] == "Plan: build the form."
    assert reply["evaluation"] == {"verdict": "concern", "reasoning": "It never says how the form is tested.",
                                   "evaluator_agent_id": agent_id(owner_client, pid, "tester"), "model": "stub"}
    # The review saw the request and the reply as data, under its own instructions.
    review = stub.requests[1]
    assert "VERDICT: PASS" in review.system and "@tester" in review.system
    assert "plan the login form" in review.turns[-1].content and "Plan: build the form." in review.turns[-1].content
    assert 'source="the reply from @cto"' in review.turns[-1].content
    # It is not a run, so it doesn't count toward steps or the run log.
    assert len(runs(owner_client, pid)) == 1


def test_a_pass(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Done.", "Verdict: PASS - covers the request.")
    post(owner_client, pid, "@cto plan")
    assert replies(owner_client, pid)[0]["evaluation"]["verdict"] == "pass"
    assert replies(owner_client, pid)[0]["evaluation"]["reasoning"] == "covers the request"


def test_an_answer_without_a_verdict_is_unclear(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Done.", "Looks fine to me I think.")
    post(owner_client, pid, "@cto plan")
    assert replies(owner_client, pid)[0]["evaluation"]["verdict"] == "unclear"


def test_the_reviewers_own_replies_are_never_reviewed(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Tests look good.")
    post(owner_client, pid, "@tester check the tests")
    assert len(stub.requests) == 1
    assert replies(owner_client, pid)[0]["evaluation"] is None


def test_the_reviewer_cannot_hand_off(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Done.", "VERDICT: CONCERN\n@se1 please rewrite everything.")
    post(owner_client, pid, "@cto plan")
    assert len(stub.requests) == 2  # @se1 never runs
    assert [m["agent_id"] for m in replies(owner_client, pid)] == [agent_id(owner_client, pid, "cto")]


def test_handoffs_still_stop_at_the_same_depth(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("@se1 build it", "VERDICT: PASS", "@cto done", "VERDICT: PASS", "@se1 again", "VERDICT: PASS",
                "@cto again", "VERDICT: PASS")
    post(owner_client, pid, "@cto plan")
    assert sorted(r["depth"] for r in runs(owner_client, pid)) == [0, 1, 2, 3]
    assert "handoffs stop at depth 3" in messages(owner_client, pid)[-1]["content"]


def test_a_failed_review_never_holds_the_reply_back(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Plan ready.", RunnerError("rate_limited", "The provider is busy. Try again shortly.",
                                           model="stub", usage=Usage(10, 0)))
    post(owner_client, pid, "@cto plan")
    [reply] = replies(owner_client, pid)
    assert reply["content"] == "Plan ready."
    assert reply["evaluation"]["verdict"] == "error"
    assert reply["evaluation"]["reasoning"] == "The provider is busy. Try again shortly."


def test_the_approval_card_shows_the_verdict(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Approval needed: deploy the site to production", "VERDICT: CONCERN\nNo rollback plan.")
    post(owner_client, pid, "@cto ship it")
    [approval] = owner_client.get(f"/api/projects/{pid}/approvals").json()
    assert approval["evaluation"]["verdict"] == "concern"
    assert approval["evaluation"]["reasoning"] == "No rollback plan."


def test_turning_it_off_restores_the_old_behaviour(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    assert reviewer(owner_client, pid, None)["evaluator_agent_id"] is None
    stub.script("Plan.")
    post(owner_client, pid, "@cto plan")
    assert len(stub.requests) == 1 and replies(owner_client, pid)[0]["evaluation"] is None


def test_removing_the_reviewer_agent_turns_it_off(owner_client, stub):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    owner_client.delete(f"/api/projects/{pid}/agents/{agent_id(owner_client, pid, 'tester')}")
    assert owner_client.get(f"/api/projects/{pid}").json()["evaluator_agent_id"] is None


def test_the_reviewer_must_be_one_of_the_projects_agents(owner_client):
    pid = setup_team(owner_client)
    other = setup_team(owner_client, with_key=False)
    r = owner_client.patch(f"/api/projects/{pid}", json={"evaluator_agent_id": agent_id(owner_client, other, "tester")})
    assert r.status_code == 404
    assert owner_client.patch(f"/api/projects/{pid}", json={"evaluator_agent_id": 99999}).status_code == 404


def test_members_cannot_turn_on_a_reviewer(owner_client, app):
    pid = setup_team(owner_client)
    member = join(app, owner_client, "sam@example.com")
    r = member.patch(f"/api/projects/{pid}", json={"evaluator_agent_id": agent_id(owner_client, pid, "tester")})
    assert r.status_code == 403


def test_the_live_event_carries_the_verdict(owner_client, app, stub):
    from app.chat.service import ChatService

    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub.script("Plan.", "VERDICT: PASS")
    events = []
    original = ChatService.emit
    ChatService.emit = lambda self, name, data: events.append((name, data)) or original(self, name, data)
    try:
        post(owner_client, pid, "@cto plan")
    finally:
        ChatService.emit = original
    reply_events = [d for n, d in events if n == "message" and d["sender_type"] == "agent"]
    assert reply_events and reply_events[0]["evaluation"]["verdict"] == "pass"


def test_a_review_is_charged_to_the_spend(owner_client, app):
    pid = setup_team(owner_client)
    reviewer(owner_client, pid)
    stub = StubRunner(["Plan.", "VERDICT: PASS"])
    stub.model = "claude-opus-5-5"  # a priced model, so the costs aren't zero
    app.state.runner_factory = lambda api_key, target=None: stub
    post(owner_client, pid, "@cto plan")

    [run] = runs(owner_client, pid)
    evaluation = replies(owner_client, pid)[0]["evaluation"]
    assert evaluation["model"] == "claude-opus-5-5"
    spent = owner_client.get("/api/settings").json()["spend_today_usd"]
    agent_only = run["cost_usd"]
    assert spent > agent_only > 0  # the review's tokens count toward today's spend as well
