"""AD-34: the daily-standup flow runs on demand and posts a summary."""
import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from tests.chat_helpers import messages, post, setup_team
from tests.flow_helpers import HOST, FakeN8n, flow_settings

WORKFLOW = Path(__file__).resolve().parents[2] / "n8n" / "daily-standup.json"
URL = f"https://{HOST}/webhook/agentdesk-daily-standup"


@pytest.fixture
def settings(settings):  # noqa: F811
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    fake.reply = httpx.Response(200, json={"text": "Standup for Website\n\nDoing:\n- Login form (@se1)"})
    app.state.flow_transport = fake.transport
    return fake


def _standup_project(client):
    pid = setup_team(client)
    agents = {a["handle"]: a["id"] for a in client.get(f"/api/projects/{pid}/agents").json()}
    client.post(f"/api/projects/{pid}/tasks", json={"title": "Login form", "status": "in_progress", "owner_agent_id": agents["se1"]})
    client.post(f"/api/projects/{pid}/tasks", json={"title": "Pricing page"})
    r = client.post(f"/api/projects/{pid}/flows/starter/daily-standup", json={"webhook_url": URL})
    assert r.status_code == 201, r.text
    return pid


def test_runs_on_demand_and_posts_the_summary(owner_client, n8n):
    pid = _standup_project(owner_client)
    post(owner_client, pid, "@flow:daily-standup")
    assert messages(owner_client, pid)[-1]["content"] == (
        "@flow:daily-standup finished:\n\nStandup for Website\n\nDoing:\n- Login form (@se1)"
    )


def test_payload_carries_the_board(owner_client, n8n):
    pid = _standup_project(owner_client)
    post(owner_client, pid, "@flow:daily-standup")
    assert n8n.payload()["board"] == [
        {"title": "Login form", "status": "in_progress", "owner": "@se1"},
        {"title": "Pricing page", "status": "todo", "owner": None},
    ]


def test_scrum_agent_can_run_it(owner_client, n8n, stub):
    pid = _standup_project(owner_client)
    stub.script("Here's today's standup.\n@flow:daily-standup")
    post(owner_client, pid, "@scrum standup please")
    assert n8n.payload()["requested_by"] == "@scrum"
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:daily-standup finished:")


def test_other_flows_do_not_get_the_board(owner_client, n8n):
    pid = setup_team(owner_client)
    owner_client.post(f"/api/projects/{pid}/flows", json={"name": "ping", "webhook_url": URL, "needs_approval": False})
    post(owner_client, pid, "@flow:ping")
    assert "board" not in n8n.payload()


def test_workflow_is_protected_by_the_secret_header():
    hook = next(n for n in json.loads(WORKFLOW.read_text())["nodes"] if n["type"] == "n8n-nodes-base.webhook")
    assert hook["parameters"]["authentication"] == "headerAuth"
    assert hook["parameters"]["responseMode"] == "responseNode"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the flow's code")
def test_summary_code_groups_the_board(tmp_path):
    code = next(n for n in json.loads(WORKFLOW.read_text())["nodes"] if n["type"] == "n8n-nodes-base.code")
    body = {
        "project": "Website",
        "board": [
            {"title": "Login form", "status": "in_progress", "owner": "@se1"},
            {"title": "Signup", "status": "done", "owner": "@se1"},
            {"title": "Pricing page", "status": "todo", "owner": None},
            {"title": "Test plan", "status": "in_review", "owner": "@tester"},
        ],
    }
    script = tmp_path / "run.js"
    script.write_text(
        "const $input = { first: () => ({ json: { body: " + json.dumps(body) + " } }) };\n"
        "const out = (() => {\n" + code["parameters"]["jsCode"] + "\n})();\n"
        "process.stdout.write(out[0].json.text);\n"
    )
    text = subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout
    assert text == (
        "Standup for Website\n\n"
        "Done since yesterday:\n- Signup (@se1)\n\n"
        "Doing:\n- Login form (@se1)\n\n"
        "Waiting for review:\n- Test plan (@tester)\n\n"
        "Up next:\n- Pricing page"
    )
