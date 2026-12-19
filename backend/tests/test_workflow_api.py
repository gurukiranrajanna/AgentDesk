"""AD-117: the workflows API. Save a draft, list it, publish it so @flow:name runs it from chat, and test-run a
draft to see each step's output."""
import httpx
import pytest
from fastapi.testclient import TestClient

from tests.chat_helpers import KEY, messages, post, runs
from tests.flow_helpers import HOST, FakeN8n, flow_settings

HOOK = f"https://{HOST}/webhook/publish"
WRITE = {"id": "write", "type": "agent", "agent": "writer", "prompt": "Write a short post about {{inputs.topic}}."}
APPROVE = {"id": "check", "type": "approval", "message": "Publish this post?"}
PUBLISH = {"id": "publish", "type": "webhook", "url": HOOK, "body": "{{steps.write}}"}
TOPIC = [{"name": "topic", "description": "What to write about"}]


@pytest.fixture
def settings(settings):  # narrows the shared fixture
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    fake.reply = httpx.Response(200, json={"text": "Posted as #42"})
    app.state.flow_transport = fake.transport
    return fake


@pytest.fixture
def pid(owner_client):
    pid = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": "Writer", "handle": "writer", "colour": "#224466"})
    assert r.status_code == 201, r.text
    owner_client.post("/api/keys", json={"api_key": KEY})
    return pid


def create(client, pid, name="publish", steps=(WRITE, PUBLISH), inputs=TOPIC, **extra):
    body = {"name": name, "definition": {"inputs": list(inputs), "steps": list(steps)}, **extra}
    r = client.post(f"/api/projects/{pid}/workflows", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def publish(client, workflow_id):
    r = client.post(f"/api/workflows/{workflow_id}/publish")
    assert r.status_code == 200, r.text
    return r.json()


# Saving and listing


def test_a_new_workflow_is_a_draft_until_published(owner_client, pid):
    wf = create(owner_client, pid, description="Writes and posts")
    assert wf["handle"] == "@flow:publish" and wf["description"] == "Writes and posts"
    assert [s["id"] for s in wf["definition"]["steps"]] == ["write", "publish"]
    assert wf["published_definition"] is None and wf["published_at"] is None
    assert wf["has_unpublished_changes"] is True

    listed = owner_client.get(f"/api/projects/{pid}/workflows").json()
    assert [w["name"] for w in listed] == ["publish"]
    assert owner_client.get(f"/api/workflows/{wf['id']}").json()["id"] == wf["id"]


def test_an_empty_workflow_can_be_saved(owner_client, pid):
    r = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "later"})
    assert r.status_code == 201, r.text
    assert r.json()["definition"] == {"inputs": [], "steps": []}


def test_saving_a_draft_leaves_the_published_version_alone(owner_client, pid):
    wf = create(owner_client, pid)
    published = publish(owner_client, wf["id"])
    assert published["has_unpublished_changes"] is False and published["published_at"]

    r = owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": {"inputs": TOPIC, "steps": [WRITE]}})
    assert r.status_code == 200, r.text
    saved = r.json()
    assert [s["id"] for s in saved["definition"]["steps"]] == ["write"]
    assert [s["id"] for s in saved["published_definition"]["steps"]] == ["write", "publish"]
    assert saved["has_unpublished_changes"] is True


def test_a_broken_definition_is_refused_with_the_reason(owner_client, pid):
    bad = {"inputs": [], "steps": [{**WRITE, "prompt": "About {{inputs.topic}}"}]}
    r = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "bad", "definition": bad})
    assert r.status_code == 422
    assert "no input called topic" in r.text


def test_names_follow_the_flow_rules(owner_client, pid):
    r = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "Has Spaces"})
    assert r.status_code == 422


def test_a_workflow_name_cant_clash_with_another_workflow_or_a_flow(owner_client, pid):
    create(owner_client, pid)
    r = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "publish"})
    assert r.status_code == 409 and "already has a workflow called publish" in r.text

    flow = owner_client.post(f"/api/projects/{pid}/flows", json={"name": "standup", "webhook_url": HOOK})
    assert flow.status_code == 201, flow.text
    r = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "standup"})
    assert r.status_code == 409 and "n8n flow called standup" in r.text

    r = owner_client.post(f"/api/projects/{pid}/flows", json={"name": "publish", "webhook_url": HOOK})
    assert r.status_code == 409 and "workflow called publish" in r.text


def test_renaming_checks_the_name_too(owner_client, pid):
    create(owner_client, pid)
    other = create(owner_client, pid, name="digest")
    r = owner_client.patch(f"/api/workflows/{other['id']}", json={"name": "publish"})
    assert r.status_code == 409
    r = owner_client.patch(f"/api/workflows/{other['id']}", json={"name": "weekly"})
    assert r.status_code == 200 and r.json()["handle"] == "@flow:weekly"


def test_the_same_name_can_be_used_in_another_project(owner_client, pid):
    create(owner_client, pid)
    other = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    create(owner_client, other, steps=(), inputs=())


def test_deleting_a_workflow_keeps_its_run_history(owner_client, pid, stub, n8n):
    wf = create(owner_client, pid)
    stub.script("Tea is a drink.")
    run = owner_client.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {"topic": "tea"}}).json()
    assert owner_client.delete(f"/api/workflows/{wf['id']}").status_code == 204
    assert owner_client.get(f"/api/workflows/{wf['id']}").status_code == 404
    kept = owner_client.get(f"/api/workflow-runs/{run['id']}").json()
    assert kept["workflow_id"] is None and kept["workflow_name"] == "publish"


# Who can change workflows


def _member(app, owner_client) -> TestClient:
    creds = {"email": "max@example.com", "password": "max has a long password"}
    token = owner_client.post("/api/workspace/invites", json={"email": creds["email"], "role": "member"}).json()["token"]
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    assert c.post("/api/auth/signup", json={**creds, "invite_token": token}).status_code == 201
    c.headers["X-CSRF-Token"] = c.cookies.get("agentdesk_csrf")
    return c


def test_members_can_read_workflows_but_not_change_or_run_them(app, owner_client, pid):
    wf = create(owner_client, pid)
    with _member(app, owner_client) as member:
        assert member.get(f"/api/projects/{pid}/workflows").status_code == 200
        assert member.get(f"/api/workflows/{wf['id']}").status_code == 200
        assert member.post(f"/api/projects/{pid}/workflows", json={"name": "mine"}).status_code == 403
        assert member.patch(f"/api/workflows/{wf['id']}", json={"description": "x"}).status_code == 403
        assert member.post(f"/api/workflows/{wf['id']}/publish").status_code == 403
        assert member.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {}}).status_code == 403
        assert member.delete(f"/api/workflows/{wf['id']}").status_code == 403


# Publishing


def test_publishing_needs_at_least_one_step(owner_client, pid):
    wf = create(owner_client, pid, name="empty", steps=(), inputs=())
    r = owner_client.post(f"/api/workflows/{wf['id']}/publish")
    assert r.status_code == 422
    assert r.json()["error"]["details"] == [{"field": "definition.steps", "message": "Add at least one step before publishing."}]


def test_publishing_names_each_step_that_couldnt_run(owner_client, pid):
    steps = [
        {**WRITE, "agent": "ghost"},
        {"id": "post", "type": "webhook", "url": "https://elsewhere.example.org/hook", "body": ""},
    ]
    wf = create(owner_client, pid, name="broken", steps=steps)
    r = owner_client.post(f"/api/workflows/{wf['id']}/publish")
    assert r.status_code == 422
    details = r.json()["error"]["details"]
    assert [d["field"] for d in details] == ["definition.steps.0", "definition.steps.1"]
    assert "@ghost, who isn't in this project" in details[0]["message"]
    assert details[1]["message"].startswith("Step 2 (post):")
    assert owner_client.get(f"/api/workflows/{wf['id']}").json()["published_definition"] is None


# Test runs


def test_a_test_run_returns_each_steps_output(owner_client, pid, stub, n8n):
    wf = create(owner_client, pid)
    stub.script("Tea is a drink.")
    r = owner_client.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {"topic": "tea"}})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "done" and run["test"] is True and run["workflow_id"] == wf["id"]
    assert [(s["step_id"], s["status"], s["output"]) for s in run["steps"]] == [
        ("write", "done", "Tea is a drink."), ("publish", "done", "Posted as #42"),
    ]
    assert stub.requests[0].turns[-1].content == "Write a short post about tea."
    assert n8n.payload()["test"] is True
    assert messages(owner_client, pid) == []  # a test run says nothing in chat


def test_a_test_run_runs_the_draft_not_the_published_version(owner_client, pid, stub, n8n):
    wf = create(owner_client, pid)
    publish(owner_client, wf["id"])
    owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": {"inputs": TOPIC, "steps": [WRITE]}})
    stub.script("Tea is a drink.")
    run = owner_client.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {"topic": "tea"}}).json()
    assert [s["step_id"] for s in run["steps"]] == ["write"]
    assert n8n.calls == []


def test_a_test_run_with_missing_inputs_is_refused(owner_client, pid, stub):
    wf = create(owner_client, pid)
    r = owner_client.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {}})
    assert r.status_code == 422 and "topic" in r.text
    assert stub.requests == []


def test_a_failed_test_run_shows_which_step_failed(owner_client, pid, stub, n8n):
    wf = create(owner_client, pid)
    stub.script("Tea is a drink.")
    n8n.reply = httpx.Response(500, text="boom")
    run = owner_client.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {"topic": "tea"}}).json()
    assert run["status"] == "failed"
    assert [(s["step_id"], s["status"]) for s in run["steps"]] == [("write", "done"), ("publish", "failed")]


# Running from chat


def test_a_published_workflow_runs_from_chat(owner_client, pid, stub, n8n):
    wf = publish(owner_client, create(owner_client, pid)["id"])
    stub.script("Tea is a drink.")
    post(owner_client, pid, "@flow:publish\ntopic: tea")

    reply = messages(owner_client, pid)[-1]
    assert reply["sender_type"] == "system" and reply["content"] == "@flow:publish finished:\n\nPosted as #42"
    (chat_run,) = runs(owner_client, pid)
    assert chat_run["kind"] == "flow" and chat_run["status"] == "done" and chat_run["workflow_run_id"]
    history = owner_client.get(f"/api/workflow-runs/{chat_run['workflow_run_id']}").json()
    assert history["workflow_id"] == wf["id"] and history["test"] is False and history["message_id"]
    assert stub.requests[0].turns[-1].content == "Write a short post about tea."


def test_chat_runs_the_published_version_not_the_draft(owner_client, pid, stub, n8n):
    wf = publish(owner_client, create(owner_client, pid)["id"])
    owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": {"inputs": TOPIC, "steps": [WRITE]}})
    stub.script("Tea is a drink.")
    post(owner_client, pid, "@flow:publish\ntopic: tea")
    assert len(n8n.calls) == 1  # the published version still has the webhook step


def test_an_unpublished_workflow_doesnt_run_from_chat(owner_client, pid, stub, n8n):
    create(owner_client, pid)
    post(owner_client, pid, "@flow:publish\ntopic: tea")
    assert stub.requests == [] and n8n.calls == []
    (chat_run,) = runs(owner_client, pid)
    assert chat_run["status"] == "failed" and chat_run["workflow_run_id"] is None


def test_missing_inputs_in_chat_say_what_to_add(owner_client, pid, stub, n8n):
    publish(owner_client, create(owner_client, pid)["id"])
    post(owner_client, pid, "@flow:publish please")
    last = messages(owner_client, pid)[-1]["content"]
    assert last.startswith("@flow:publish could not run: it needs topic.") and "topic: ..." in last
    assert stub.requests == []


def test_a_failed_step_is_reported_in_chat(owner_client, pid, stub, n8n):
    publish(owner_client, create(owner_client, pid)["id"])
    stub.script("Tea is a drink.")
    n8n.reply = httpx.Response(500, text="boom")
    post(owner_client, pid, "@flow:publish\ntopic: tea")
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:publish could not run:")
    assert runs(owner_client, pid)[0]["status"] == "failed"


def test_a_workflow_waiting_for_approval_finishes_in_chat_once_approved(owner_client, pid, stub, n8n):
    publish(owner_client, create(owner_client, pid, steps=(WRITE, APPROVE, PUBLISH))["id"])
    stub.script("Tea is a drink.")
    post(owner_client, pid, "@flow:publish\ntopic: tea")

    (chat_run,) = runs(owner_client, pid)
    assert chat_run["status"] == "queued"
    card = messages(owner_client, pid)[-1]
    assert card["content"] == "@flow:publish is waiting for your approval: Publish this post?"

    assert owner_client.post(f"/api/approvals/{card['approval_id']}/approve").status_code == 200
    assert messages(owner_client, pid)[-1]["content"] == "@flow:publish finished:\n\nPosted as #42"
    assert runs(owner_client, pid)[0]["status"] == "done"


def test_a_rejected_workflow_says_so_in_chat(owner_client, pid, stub, n8n):
    publish(owner_client, create(owner_client, pid, steps=(WRITE, APPROVE, PUBLISH))["id"])
    stub.script("Tea is a drink.")
    post(owner_client, pid, "@flow:publish\ntopic: tea")
    card = messages(owner_client, pid)[-1]
    owner_client.post(f"/api/approvals/{card['approval_id']}/reject")
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:publish could not run:")
    assert runs(owner_client, pid)[0]["status"] == "failed" and n8n.calls == []


def test_a_retried_chat_run_reports_its_result_in_chat(owner_client, pid, stub, n8n):
    publish(owner_client, create(owner_client, pid)["id"])
    stub.script("Tea is a drink.")
    n8n.reply = httpx.Response(500, text="boom")
    post(owner_client, pid, "@flow:publish\ntopic: tea")
    workflow_run_id = runs(owner_client, pid)[0]["workflow_run_id"]

    n8n.reply = httpx.Response(200, json={"text": "Posted as #43"})
    assert owner_client.post(f"/api/workflow-runs/{workflow_run_id}/retry").status_code == 202
    assert messages(owner_client, pid)[-1]["content"] == "@flow:publish finished:\n\nPosted as #43"
    assert runs(owner_client, pid)[0]["status"] == "done"


# AD-56: the builder's arrows have to describe what the engine will run


def _with_arrows(*edges, steps=(WRITE, PUBLISH)):
    ids = [s["id"] for s in steps]
    return {
        "inputs": list(TOPIC),
        "steps": list(steps),
        "layout": {"positions": {i: {"x": 10, "y": 10} for i in ids}, "edges": [list(e) for e in edges]},
    }


def _refused(client, wf_id):
    r = client.post(f"/api/workflows/{wf_id}/publish")
    assert r.status_code == 422, r.text
    return r.json()["error"]["details"]


def test_a_workflow_with_a_loop_cannot_be_published(owner_client, pid):
    wf = create(owner_client, pid)
    r = owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": _with_arrows(("write", "publish"), ("publish", "write"))})
    assert r.status_code == 200, r.text
    details = _refused(owner_client, wf["id"])
    assert details == [{
        "field": "definition.layout.edges",
        "message": "The arrows go round in a loop (write → publish → write). A workflow with a loop can't be published.",
    }]
    assert owner_client.get(f"/api/workflows/{wf['id']}").json()["published_definition"] is None


def test_a_step_with_no_arrows_is_flagged(owner_client, pid):
    approve = {"id": "check", "type": "approval", "message": "ok?"}
    wf = create(owner_client, pid)
    owner_client.patch(
        f"/api/workflows/{wf['id']}",
        json={"definition": _with_arrows(("write", "publish"), steps=(WRITE, PUBLISH, approve))},
    )
    assert _refused(owner_client, wf["id"]) == [
        {"field": "definition.steps.2", "message": "Step 3 (check) isn't joined to the other steps."}
    ]


def test_arrows_must_follow_the_order_the_steps_run_in(owner_client, pid):
    approve = {"id": "check", "type": "approval", "message": "ok?"}
    wf = create(owner_client, pid)
    owner_client.patch(
        f"/api/workflows/{wf['id']}",
        json={"definition": _with_arrows(("write", "publish"), ("check", "publish"), steps=(WRITE, PUBLISH, approve))},
    )
    assert _refused(owner_client, wf["id"])[0]["message"].startswith("The arrows don't join the steps into one line")


def test_a_drawn_workflow_in_one_line_publishes(owner_client, pid):
    wf = create(owner_client, pid)
    owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": _with_arrows(("write", "publish"))})
    assert publish(owner_client, wf["id"])["published_definition"]["layout"]["edges"] == [["write", "publish"]]
