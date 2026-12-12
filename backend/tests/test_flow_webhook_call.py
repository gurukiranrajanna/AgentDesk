"""AD-30: call an n8n webhook, wait for its result with a timeout, and show it in chat."""
import httpx
import pytest

from app.flow_client import FlowCallError, call_webhook
from tests.chat_helpers import messages, post, runs, setup_team
from tests.flow_helpers import HOST, SECRET, FakeN8n, add_flow, flow_settings


@pytest.fixture
def settings(settings):  # noqa: F811 - narrows the shared fixture
    return flow_settings(settings)


@pytest.fixture
def n8n(app):
    fake = FakeN8n()
    app.state.flow_transport = fake.transport
    return fake


def test_result_shows_in_chat_and_is_recorded(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", needs_approval=False)
    n8n.reply = httpx.Response(200, json={"text": "Yesterday: login page. Today: pricing."})
    sent = post(owner_client, pid, "@flow:standup for today")

    last = messages(owner_client, pid)[-1]
    assert last["sender_type"] == "system"
    assert last["content"] == "@flow:standup finished:\n\nYesterday: login page. Today: pricing."
    run = runs(owner_client, pid, message_id=sent["id"])[0]
    assert run["kind"] == "flow" and run["status"] == "done" and run["flow_id"] is not None
    assert run["reply_message_id"] == last["id"]


def test_call_carries_secret_and_payload(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", needs_approval=False)
    post(owner_client, pid, "@flow:standup please")
    request = n8n.calls[0]
    assert request.url.host == HOST and request.method == "POST"
    assert request.headers["X-AgentDesk-Flow-Secret"] == SECRET
    body = n8n.payload()
    assert body["flow"] == "standup" and body["requested_by"] == "owner" and body["text"] == "@flow:standup please"


def test_timeout_gives_a_clear_error(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", needs_approval=False)
    n8n.reply = httpx.ReadTimeout("slow")
    sent = post(owner_client, pid, "@flow:standup")
    assert messages(owner_client, pid)[-1]["content"] == (
        "@flow:standup could not run: The flow didn't answer within 2 seconds."
    )
    assert runs(owner_client, pid, message_id=sent["id"])[0]["status"] == "failed"


def test_http_error_is_reported(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", needs_approval=False)
    n8n.reply = httpx.Response(500, text="boom")
    post(owner_client, pid, "@flow:standup")
    assert messages(owner_client, pid)[-1]["content"].endswith("The flow answered with HTTP 500.")


def test_unknown_flow_gets_a_reply(owner_client, app, n8n):
    pid = setup_team(owner_client)
    post(owner_client, pid, "@flow:nope")
    assert "no flow with that name" in messages(owner_client, pid)[-1]["content"]
    assert n8n.calls == []


def test_turned_off_flow_is_not_called(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", enabled=False, needs_approval=False)
    post(owner_client, pid, "@flow:standup")
    assert "turned off" in messages(owner_client, pid)[-1]["content"]
    assert n8n.calls == []


def test_non_allowlisted_url_is_not_called(owner_client, app, n8n):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", url="https://elsewhere.example.com/webhook/x", needs_approval=False)
    post(owner_client, pid, "@flow:standup")
    assert "allowlist" in messages(owner_client, pid)[-1]["content"]
    assert n8n.calls == []


def test_agent_can_launch_a_flow_by_handoff(owner_client, app, n8n, stub):
    pid = setup_team(owner_client)
    add_flow(app, pid, "standup", needs_approval=False)
    stub.script("Running the standup.\n@flow:standup")
    post(owner_client, pid, "@ceo run the standup")
    assert n8n.payload()["requested_by"] == "@ceo"
    assert messages(owner_client, pid)[-1]["content"].startswith("@flow:standup finished:")


@pytest.mark.parametrize(
    ("response", "text"),
    [
        (httpx.Response(200, json=[{"summary": "Done"}]), "Done"),
        (httpx.Response(200, json={"issue": 12}), '{\n  "issue": 12\n}'),
        (httpx.Response(200, text="plain answer"), "plain answer"),
        (httpx.Response(200, text=""), "The flow finished without returning any text."),
    ],
)
def test_result_text_shapes(response, text):
    transport = httpx.MockTransport(lambda request: response)
    result = call_webhook(f"https://{HOST}/w", {}, {}, 1.0, transport=transport)
    assert result.text == text


def test_redirects_are_not_followed():
    transport = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "https://evil.example.com"}))
    with pytest.raises(FlowCallError, match="redirect"):
        call_webhook(f"https://{HOST}/w", {}, {}, 1.0, transport=transport)


def test_refused_secret_is_explained():
    transport = httpx.MockTransport(lambda r: httpx.Response(403))
    with pytest.raises(FlowCallError, match="AGENTDESK_FLOW_SECRET"):
        call_webhook(f"https://{HOST}/w", {}, {}, 1.0, transport=transport)
