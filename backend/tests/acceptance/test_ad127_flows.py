"""AD-127 acceptance: a flow result shows in the chat and a timeout shows a clear error.

Messages here are written exactly as the launcher (AD-104, frontend FlowLauncher.tsx) writes them: the flow
handle on the first line, then one "name: value" line per input. Covers AD-30, AD-33, AD-34, AD-107, AD-120.
"""
import httpx
import pytest

from tests.chat_helpers import messages, post, runs, setup_team
from tests.flow_helpers import HOST, FakeN8n, flow_settings

URL = f"https://{HOST}/webhook/agentdesk"


@pytest.fixture
def settings(settings):  # noqa: F811 - narrows the shared fixture
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    app.state.flow_transport = fake.transport
    return fake


def starter(c, pid, name, needs_approval=False):
    flow = c.post(f"/api/projects/{pid}/flows/starter/{name}", json={"webhook_url": f"{URL}-{name}"}).json()
    if not needs_approval:
        c.patch(f"/api/projects/{pid}/flows/{flow['id']}", json={"needs_approval": False})
    return flow


def test_flow_list_shows_both_starter_flows_with_their_inputs(owner_client):
    c = owner_client
    pid = setup_team(c)
    starter(c, pid, "create-issue", needs_approval=True)
    starter(c, pid, "daily-standup")
    listed = {f["handle"]: f for f in c.get(f"/api/projects/{pid}/flows").json()}
    assert set(listed) == {"@flow:create-issue", "@flow:daily-standup"}
    assert [i["name"] for i in listed["@flow:create-issue"]["inputs"]] == ["title", "body"]
    assert listed["@flow:create-issue"]["needs_approval"] is True


def test_launcher_message_runs_the_flow_and_the_result_shows_in_chat(owner_client, n8n):
    c = owner_client
    pid = setup_team(c)
    starter(c, pid, "create-issue")
    n8n.reply = httpx.Response(200, json={"text": "Created issue #7: Checkout fails"})
    sent = post(c, pid, "@flow:create-issue\ntitle: Checkout fails\nbody: On Safari only")

    assert n8n.payload()["inputs"] == {"title": "Checkout fails", "body": "On Safari only"}
    last = messages(c, pid)[-1]
    assert last["content"] == "@flow:create-issue finished:\n\nCreated issue #7: Checkout fails"
    [run] = runs(c, pid, message_id=sent["id"])
    assert run["kind"] == "flow" and run["status"] == "done" and run["reply_message_id"] == last["id"]


def test_standup_result_shows_in_chat(owner_client, n8n):
    c = owner_client
    pid = setup_team(c)
    starter(c, pid, "daily-standup")
    n8n.reply = httpx.Response(200, json={"text": "Standup for Website\n\nNothing in progress."})
    post(c, pid, "@flow:daily-standup")
    assert messages(c, pid)[-1]["content"].endswith("Nothing in progress.")


def test_timeout_shows_a_clear_error(owner_client, n8n):
    c = owner_client
    pid = setup_team(c)
    starter(c, pid, "daily-standup")
    n8n.reply = httpx.ReadTimeout("slow")
    sent = post(c, pid, "@flow:daily-standup")
    last = messages(c, pid)[-1]
    assert last["sender_type"] == "system"
    assert last["content"] == "@flow:daily-standup could not run: The flow didn't answer within 2 seconds."
    assert runs(c, pid, message_id=sent["id"])[0]["status"] == "failed"


def test_flow_that_needs_approval_waits_for_the_owner(owner_client, n8n):
    c = owner_client
    pid = setup_team(c)
    starter(c, pid, "create-issue", needs_approval=True)
    post(c, pid, "@flow:create-issue\ntitle: Checkout fails\nbody: Safari")
    assert n8n.calls == []
    pending = c.get(f"/api/projects/{pid}/approvals", params={"status": "pending"}).json()
    assert len(pending) == 1
