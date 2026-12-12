from app.runners import RunnerError
from tests.chat_helpers import KEY, messages, post, runs, setup_team


def test_every_reply_has_a_run_record(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Plan: ship the login page first.", "I'll draft the API.")
    sent = post(owner_client, pid, "@ceo and @cto, what's first?")

    log = messages(owner_client, pid)
    replies = [m for m in log if m["sender_type"] == "agent"]
    assert [m["content"] for m in replies] == ["Plan: ship the login page first.", "I'll draft the API."]

    records = runs(owner_client, pid, message_id=sent["id"])
    assert len(records) == 2
    by_reply = {r["reply_message_id"]: r for r in records}
    for reply in replies:
        run = by_reply[reply["id"]]
        assert run["agent_id"] == reply["agent_id"]
        assert run["status"] == "done"
        assert run["input"] == "@ceo and @cto, what's first?"
        assert run["output"] == reply["content"]
        assert run["started_at"] and run["finished_at"] and run["depth"] == 0


def test_agent_sees_its_prompt_and_the_chat(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "hello everyone")
    post(owner_client, pid, "@cto pick a database")
    request = stub.requests[-1]
    assert "(@cto)" in request.system and "Website" in request.system
    assert "@se1 please build" in request.system  # team rules
    assert [t.role for t in request.turns] == ["user"]
    assert request.turns[0].content == "Owner: hello everyone\n\nOwner: @cto pick a database"


def test_own_replies_are_the_assistant_side(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("SQLite for now.")
    post(owner_client, pid, "@cto pick a database")
    post(owner_client, pid, "@cto why?")
    assert [t.role for t in stub.requests[-1].turns] == ["user", "assistant", "user"]


def test_failed_run_is_recorded_with_a_clear_error(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script(RunnerError("timeout", "The provider did not answer in time."))
    sent = post(owner_client, pid, "@cto are you there?")
    [run] = runs(owner_client, pid, message_id=sent["id"])
    assert run["status"] == "failed"
    assert run["error"] == "The provider did not answer in time."
    assert run["reply_message_id"] is None
    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system"
    assert last["content"] == "@cto could not reply: The provider did not answer in time."


def test_no_key_fails_the_run_and_says_so(owner_client, stub):
    pid = setup_team(owner_client, with_key=False)
    sent = post(owner_client, pid, "@cto hi")
    [run] = runs(owner_client, pid, message_id=sent["id"])
    assert run["status"] == "failed" and "No LLM key" in run["error"]
    assert stub.requests == []


def test_secrets_are_redacted_in_run_records(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script(f"the key is {KEY}")
    sent = post(owner_client, pid, "@cto my other key is sk-ant-api03-abcdefghijklmnop")
    [run] = runs(owner_client, pid, message_id=sent["id"])
    assert KEY not in run["output"] and "sk-ant-api03-abcdefghijklmnop" not in run["input"]
    assert KEY not in messages(owner_client, pid)[-1]["content"]


def test_plain_message_starts_no_run(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "just a note to self")
    assert runs(owner_client, pid) == [] and stub.requests == []


def test_read_one_run_and_scope(owner_client, stub):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@cto hi")
    run_id = runs(owner_client, pid)[0]["id"]
    assert owner_client.get(f"/api/projects/{pid}/runs/{run_id}").status_code == 200
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert owner_client.get(f"/api/projects/{other}/runs/{run_id}").status_code == 404
