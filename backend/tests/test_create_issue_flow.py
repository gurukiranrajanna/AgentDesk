"""AD-33: the create-issue flow; running it from chat creates the issue."""
import json
from pathlib import Path

import httpx
import pytest

from tests.chat_helpers import messages, post, setup_team
from tests.flow_helpers import HOST, FakeN8n, flow_settings

WORKFLOW = Path(__file__).resolve().parents[2] / "n8n" / "create-issue.json"
URL = f"https://{HOST}/webhook/agentdesk-create-issue"


@pytest.fixture
def settings(settings):  # noqa: F811
    return flow_settings(settings)


def test_starter_adds_the_flow_with_its_inputs(owner_client):
    pid = setup_team(owner_client)
    r = owner_client.post(f"/api/projects/{pid}/flows/starter/create-issue", json={"webhook_url": URL})
    assert r.status_code == 201, r.text
    flow = r.json()
    assert flow["handle"] == "@flow:create-issue"
    assert [i["name"] for i in flow["inputs"]] == ["title", "body"]
    assert flow["needs_approval"] is True


def test_unknown_starter_is_not_found(owner_client):
    pid = setup_team(owner_client)
    assert owner_client.post(f"/api/projects/{pid}/flows/starter/nope", json={"webhook_url": URL}).status_code == 404


def test_running_from_chat_creates_the_issue(owner_client, app):
    n8n = FakeN8n()
    n8n.reply = httpx.Response(200, json={"text": "Created issue #12: Login button is broken\nhttps://github.com/o/r/issues/12"})
    app.state.flow_transport = n8n.transport
    pid = setup_team(owner_client)
    fid = owner_client.post(f"/api/projects/{pid}/flows/starter/create-issue", json={"webhook_url": URL}).json()["id"]
    owner_client.patch(f"/api/projects/{pid}/flows/{fid}", json={"needs_approval": False})

    post(owner_client, pid, "@flow:create-issue\ntitle: Login button is broken\nbody: Safari only")

    assert n8n.payload()["inputs"] == {"title": "Login button is broken", "body": "Safari only"}
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:create-issue finished:\n\nCreated issue #12")


def test_workflow_refuses_calls_without_the_secret_header():
    nodes = {n["name"]: n for n in json.loads(WORKFLOW.read_text())["nodes"]}
    hook = nodes["AgentDesk webhook"]
    assert hook["type"] == "n8n-nodes-base.webhook"
    assert hook["parameters"]["authentication"] == "headerAuth"
    assert hook["credentials"]["httpHeaderAuth"]["name"] == "AgentDesk flow secret"


def test_workflow_waits_and_replies_with_the_result():
    data = json.loads(WORKFLOW.read_text())
    nodes = {n["name"]: n for n in data["nodes"]}
    assert nodes["AgentDesk webhook"]["parameters"]["responseMode"] == "responseNode"
    assert "inputs.title" in nodes["Create GitHub issue"]["parameters"]["title"]
    assert nodes["Reply to AgentDesk"]["type"] == "n8n-nodes-base.respondToWebhook"
    chain = data["connections"]
    assert chain["AgentDesk webhook"]["main"][0][0]["node"] == "Create GitHub issue"
    assert chain["Create GitHub issue"]["main"][0][0]["node"] == "Reply to AgentDesk"


def test_workflow_carries_no_real_secrets():
    text = WORKFLOW.read_text()
    assert "YOUR_GITHUB_OWNER" in text
    assert '"id": "' not in json.dumps([n.get("credentials") for n in json.loads(text)["nodes"]])
