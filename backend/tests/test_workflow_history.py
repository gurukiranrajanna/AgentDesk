"""AD-50: every run and step attempt is recorded, a failing step can try again, and a failed run can be
retried from the step that failed without running the earlier steps again."""
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.models import Project
from app.runners import RunnerError
from app.workflows.definition import Definition
from app.workflows.steps import engine_for
from tests.chat_helpers import KEY
from tests.flow_helpers import HOST, FakeN8n, flow_settings

HOOK = f"https://{HOST}/webhook/publish"
BUSY = RunnerError("overloaded", "The provider is busy.")


@pytest.fixture
def settings(settings):
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    app.state.flow_transport = fake.transport
    return fake


@pytest.fixture
def project_id(owner_client):
    pid = owner_client.post("/api/projects", json={"name": "Blog"}).json()["id"]
    owner_client.post(f"/api/projects/{pid}/agents", json={"name": "Writer", "handle": "writer", "colour": "#224466"})
    owner_client.post("/api/keys", json={"api_key": KEY})
    return pid


def run_workflow(app, project_id, steps) -> int:
    with app.state.db.SessionLocal() as db:
        definition = Definition.model_validate({"steps": steps})
        return engine_for(db, app.state).start(db.get(Project, project_id), definition, {}, name="publish").id


def detail(client, run_id) -> dict:
    r = client.get(f"/api/workflow-runs/{run_id}")
    assert r.status_code == 200, r.text
    return r.json()


THREE = [
    {"id": "one", "type": "agent", "agent": "writer", "prompt": "First"},
    {"id": "two", "type": "agent", "agent": "writer", "prompt": "Second after {{previous}}"},
    {"id": "three", "type": "agent", "agent": "writer", "prompt": "Third after {{previous}}"},
]


# History


def test_a_run_and_its_steps_are_in_the_history(app, owner_client, project_id, stub):
    stub.script("a", "b", "c")
    run_id = run_workflow(app, project_id, THREE)
    run = detail(owner_client, run_id)
    assert run["status"] == "done" and run["output"] == "c" and run["workflow_name"] == "publish"
    assert run["inputs"] == {}
    assert [(s["step_id"], s["status"], s["attempt"], s["output"]) for s in run["steps"]] == [
        ("one", "done", 1, "a"), ("two", "done", 1, "b"), ("three", "done", 1, "c"),
    ]
    assert run["steps"][1]["input"] == "Second after a"
    assert all(s["model"] == "stub" and s["cost_usd"] >= 0 and s["finished_at"] for s in run["steps"])


def test_the_project_history_lists_runs_newest_first_with_paging(app, owner_client, project_id, stub):
    ids = [run_workflow(app, project_id, THREE[:1]) for _ in range(3)]
    page = owner_client.get(f"/api/projects/{project_id}/workflow-runs", params={"limit": 2}).json()
    assert [r["id"] for r in page["items"]] == [ids[2], ids[1]]
    assert page["next_before_id"] == ids[1]
    rest = owner_client.get(
        f"/api/projects/{project_id}/workflow-runs", params={"limit": 2, "before_id": page["next_before_id"]}
    ).json()
    assert [r["id"] for r in rest["items"]] == [ids[0]] and rest["next_before_id"] is None
    assert "steps" not in page["items"][0]


def test_the_history_can_be_filtered_by_status(app, owner_client, project_id, stub):
    stub.script("ok", BUSY)
    done = run_workflow(app, project_id, THREE[:1])
    failed = run_workflow(app, project_id, THREE[:1])
    by_status = {
        s: [r["id"] for r in owner_client.get(f"/api/projects/{project_id}/workflow-runs", params={"status": s}).json()["items"]]
        for s in ("done", "failed")
    }
    assert by_status == {"done": [done], "failed": [failed]}
    assert owner_client.get(f"/api/projects/{project_id}/workflow-runs", params={"status": "lost"}).status_code == 422


def test_another_workspace_cant_see_a_run(app, client, owner_client, project_id, stub):
    run_id = run_workflow(app, project_id, THREE[:1])
    app.state.settings.signup = "open"
    with TestClient(app, base_url="http://127.0.0.1:8000") as other:
        assert other.post("/api/auth/signup", json={"email": "bob@example.com", "password": "bob has a long password"}).status_code == 201
        other.headers["X-CSRF-Token"] = other.cookies.get("agentdesk_csrf")
        assert other.get(f"/api/workflow-runs/{run_id}").status_code == 404
        assert other.post(f"/api/workflow-runs/{run_id}/retry").status_code == 404
        assert other.get(f"/api/projects/{project_id}/workflow-runs").status_code == 404
    assert owner_client.get("/api/workflow-runs/99999").status_code == 404


# Retrying a failed run


def test_a_failed_step_is_retried_without_rerunning_earlier_steps(app, owner_client, project_id, stub):
    stub.script("a", BUSY)
    run_id = run_workflow(app, project_id, THREE)
    assert detail(owner_client, run_id)["status"] == "failed"

    stub.script("b", "c")
    r = owner_client.post(f"/api/workflow-runs/{run_id}/retry")
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "running" and r.json()["error"] == ""

    run = detail(owner_client, run_id)
    assert run["status"] == "done" and run["output"] == "c" and run["error"] == ""
    assert [(s["step_id"], s["status"], s["attempt"]) for s in run["steps"]] == [
        ("one", "done", 1), ("two", "failed", 1), ("two", "done", 2), ("three", "done", 1),
    ]
    prompts = [r.turns[-1].content for r in stub.requests]
    assert prompts == ["First", "Second after a", "Second after a", "Third after b"]  # "First" ran once


def test_only_a_failed_run_can_be_retried(app, owner_client, project_id, stub):
    run_id = run_workflow(app, project_id, THREE[:1])
    r = owner_client.post(f"/api/workflow-runs/{run_id}/retry")
    assert r.status_code == 409
    assert r.json()["error"]["message"] == f"Workflow run {run_id} hasn't failed, so there's nothing to retry."


def test_a_retry_that_fails_again_records_another_attempt(app, owner_client, project_id, stub):
    stub.script(BUSY, BUSY)
    run_id = run_workflow(app, project_id, THREE[:1])
    owner_client.post(f"/api/workflow-runs/{run_id}/retry")
    run = detail(owner_client, run_id)
    assert run["status"] == "failed" and run["error"] == "Step 1 (one) failed: @writer could not reply: The provider is busy."
    assert [(s["status"], s["attempt"]) for s in run["steps"]] == [("failed", 1), ("failed", 2)]


def test_a_retry_uses_the_definition_the_run_started_with(app, owner_client, project_id, stub):
    stub.script(BUSY)
    run_id = run_workflow(app, project_id, THREE[:1])
    stub.script("ok")
    owner_client.post(f"/api/workflow-runs/{run_id}/retry")
    assert stub.requests[-1].turns[-1].content == "First"


def test_a_rejected_approval_asks_again_on_retry(app, owner_client, project_id, n8n, stub):
    steps = [{"id": "check", "type": "approval", "message": "Go?"}, {"id": "post", "type": "webhook", "url": HOOK, "body": "x"}]
    run_id = run_workflow(app, project_id, steps)
    first = owner_client.get(f"/api/projects/{project_id}/approvals").json()[0]
    owner_client.post(f"/api/approvals/{first['id']}/reject")
    assert detail(owner_client, run_id)["status"] == "failed"

    owner_client.post(f"/api/workflow-runs/{run_id}/retry")
    assert detail(owner_client, run_id)["status"] == "waiting"
    second = [a for a in owner_client.get(f"/api/projects/{project_id}/approvals").json() if a["status"] == "pending"]
    assert len(second) == 1 and second[0]["id"] != first["id"]
    owner_client.post(f"/api/approvals/{second[0]['id']}/approve")
    assert detail(owner_client, run_id)["status"] == "done"
    assert len(n8n.calls) == 1


# Automatic retries within a run


def test_a_step_with_retries_tries_again_at_once(app, owner_client, project_id, stub):
    stub.script(BUSY, BUSY, "third time")
    run_id = run_workflow(app, project_id, [{**THREE[0], "retries": 2}])
    run = detail(owner_client, run_id)
    assert run["status"] == "done" and run["output"] == "third time"
    assert [(s["status"], s["attempt"], s["error"]) for s in run["steps"]] == [
        ("failed", 1, "@writer could not reply: The provider is busy."),
        ("failed", 2, "@writer could not reply: The provider is busy."),
        ("done", 3, ""),
    ]


def test_retries_run_out(app, owner_client, project_id, stub):
    stub.script(BUSY, BUSY, "never")
    run_id = run_workflow(app, project_id, [{**THREE[0], "retries": 1}])
    run = detail(owner_client, run_id)
    assert run["status"] == "failed" and len(run["steps"]) == 2
    assert len(stub.requests) == 2


def test_a_webhook_step_with_retries_tries_again(app, owner_client, project_id, n8n):
    replies = iter([httpx.Response(502), httpx.Response(200, json={"text": "posted"})])
    n8n.reply = None

    def answer(request):
        n8n.calls.append(request)
        return next(replies)

    app.state.flow_transport = httpx.MockTransport(answer)
    run_id = run_workflow(app, project_id, [{"id": "post", "type": "webhook", "url": HOOK, "body": "x", "retries": 1}])
    run = detail(owner_client, run_id)
    assert run["status"] == "done" and run["output"] == "posted"
    assert [s["error"] for s in run["steps"]] == ["The flow answered with HTTP 502.", ""]


def test_mistakes_that_a_retry_cant_fix_arent_retried(app, owner_client, project_id, n8n, stub):
    run_id = run_workflow(app, project_id, [{"id": "ask", "type": "agent", "agent": "editor", "prompt": "x", "retries": 3}])
    assert len(detail(owner_client, run_id)["steps"]) == 1
    run_id = run_workflow(app, project_id, [{"id": "post", "type": "webhook", "url": "https://evil.example.org/x", "retries": 3}])
    assert len(detail(owner_client, run_id)["steps"]) == 1
    assert n8n.calls == []


def test_retries_are_limited_and_only_for_agent_and_webhook_steps():
    with pytest.raises(ValidationError):
        Definition.model_validate({"steps": [{**THREE[0], "retries": 4}]})
    with pytest.raises(ValidationError):
        Definition.model_validate({"steps": [{"id": "check", "type": "approval", "message": "Go?", "retries": 1}]})
