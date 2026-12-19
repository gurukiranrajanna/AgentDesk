"""AD-132: the V2 workflow path end to end, the way the builder drives it.

Each piece has its own tests (AD-47 to AD-51 in test_workflow_*.py, AD-117 and AD-56 in test_workflow_api.py,
AD-55 and AD-113 in the frontend). This file walks one workflow through all of them in order: drawn as a draft,
refused while its arrows loop, tried out with a test run, published, run from chat through an approval, and
retried from its history after a failure.
"""
import httpx
import pytest

from tests.chat_helpers import KEY, messages, post, runs
from tests.flow_helpers import HOST, FakeN8n, flow_settings

HOOK = f"https://{HOST}/webhook/blog"
STEPS = [
    {"id": "write", "name": "Draft the post", "type": "agent", "agent": "writer", "prompt": "Write about {{inputs.topic}}.", "retries": 0},
    {"id": "check", "type": "approval", "message": "Post this?\n\n{{steps.write}}"},
    {"id": "post", "type": "webhook", "url": HOOK, "body": "{{steps.write}}", "retries": 0},
]
INPUTS = [{"name": "topic", "description": "What to write about", "required": True}]


@pytest.fixture
def settings(settings):
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    fake.reply = httpx.Response(200, json={"text": "Posted as #7"})
    app.state.flow_transport = fake.transport
    return fake


@pytest.fixture
def pid(owner_client):
    pid = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    owner_client.post(f"/api/projects/{pid}/agents", json={"name": "Writer", "handle": "writer", "colour": "#224466"})
    owner_client.post("/api/keys", json={"api_key": KEY})
    return pid


def drawn(*edges):
    """A definition as the builder saves it: steps in run order, with where they sit and the arrows."""
    return {
        "inputs": INPUTS,
        "steps": STEPS,
        "layout": {
            "positions": {s["id"]: {"x": 40 + 260 * n, "y": 80} for n, s in enumerate(STEPS)},
            "edges": [list(e) for e in edges],
        },
    }


def test_a_drawn_workflow_from_draft_to_chat_and_back(owner_client, pid, stub, n8n):
    # The list page makes an empty draft, and the builder saves it as it's drawn.
    wf = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "blog"}).json()
    assert wf["handle"] == "@flow:blog" and wf["definition"]["steps"] == []
    assert owner_client.post(f"/api/workflows/{wf['id']}/publish").status_code == 422  # nothing to run yet

    # Arrows that go round in a loop save as a draft, but a workflow with a loop can't be published.
    looped = drawn(("write", "check"), ("check", "post"), ("post", "check"))
    assert owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": looped}).status_code == 200
    r = owner_client.post(f"/api/workflows/{wf['id']}/publish")
    assert r.status_code == 422
    assert "loop (check → post → check)" in r.json()["error"]["details"][0]["message"]
    post(owner_client, pid, "@flow:blog\ntopic: tea")
    assert stub.requests == [] and n8n.calls == []  # a draft never runs from chat

    # Fix the arrows and try the draft out first: a test run stops at the approval and says so.
    owner_client.patch(f"/api/workflows/{wf['id']}", json={"definition": drawn(("write", "check"), ("check", "post"))})
    stub.script("Tea is lovely.")
    test = owner_client.post(f"/api/workflows/{wf['id']}/test-run", json={"inputs": {"topic": "tea"}}).json()
    assert test["test"] is True and test["status"] == "waiting"
    assert [(s["step_id"], s["status"]) for s in test["steps"]] == [("write", "done"), ("check", "waiting")]
    assert test["steps"][0]["output"] == "Tea is lovely."
    assert n8n.calls == []

    # Publish, then run it from chat: it waits for approval, then posts and reports back in chat.
    published = owner_client.post(f"/api/workflows/{wf['id']}/publish").json()
    assert published["has_unpublished_changes"] is False
    assert published["published_definition"]["layout"]["edges"] == [["write", "check"], ["check", "post"]]
    stub.script("Tea is a drink.")
    n8n.reply = httpx.Response(500, text="boom")
    post(owner_client, pid, "@flow:blog\ntopic: tea")
    card = messages(owner_client, pid)[-1]
    assert card["content"].startswith("@flow:blog is waiting for your approval: Post this?")
    assert owner_client.post(f"/api/approvals/{card['approval_id']}/approve").status_code == 200

    # The webhook fails, so chat says so, and the run history shows which step failed.
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:blog could not run:")
    history = owner_client.get(f"/api/projects/{pid}/workflow-runs", params={"workflow_id": wf["id"]}).json()["items"]
    assert [(h["test"], h["status"]) for h in history] == [(False, "failed"), (True, "waiting")]
    failed = owner_client.get(f"/api/workflow-runs/{history[0]['id']}").json()
    assert [(s["step_id"], s["status"]) for s in failed["steps"]][-1] == ("post", "failed")

    # Retry from the failed step: the post goes out, nothing is asked again, and chat gets the result.
    n8n.reply = httpx.Response(200, json={"text": "Posted as #7"})
    assert owner_client.post(f"/api/workflow-runs/{failed['id']}/retry").status_code == 202
    done = owner_client.get(f"/api/workflow-runs/{failed['id']}").json()
    assert done["status"] == "done" and done["output"] == "Posted as #7"
    assert [s["attempt"] for s in done["steps"] if s["step_id"] == "post"] == [1, 2]
    assert sum(1 for s in done["steps"] if s["step_id"] in ("write", "check")) == 2
    assert len(n8n.calls) == 2 and n8n.payload()["text"] == "Tea is a drink." and n8n.payload()["test"] is False
    assert messages(owner_client, pid)[-1]["content"] == "@flow:blog finished:\n\nPosted as #7"
    assert runs(owner_client, pid)[0]["status"] == "done"


def test_editing_a_published_workflow_keeps_chat_on_the_published_version_until_republished(owner_client, pid, stub, n8n):
    wf = owner_client.post(
        f"/api/projects/{pid}/workflows", json={"name": "blog", "definition": drawn(("write", "check"), ("check", "post"))}
    ).json()
    owner_client.post(f"/api/workflows/{wf['id']}/publish")

    # Draw a loop into the draft: chat still runs the published version, and the loop can't go live.
    owner_client.patch(
        f"/api/workflows/{wf['id']}", json={"definition": drawn(("write", "check"), ("check", "post"), ("post", "write"))}
    )
    assert owner_client.get(f"/api/workflows/{wf['id']}").json()["has_unpublished_changes"] is True
    assert owner_client.post(f"/api/workflows/{wf['id']}/publish").status_code == 422
    stub.script("Tea is a drink.")
    post(owner_client, pid, "@flow:blog\ntopic: tea")
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:blog is waiting for your approval")
