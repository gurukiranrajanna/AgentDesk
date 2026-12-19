"""AD-60: a Slack thread and its project chat stay in step: a reply on either side appears on the other."""
import pytest

from tests.chat_helpers import messages, setup_team
from tests.slack_helpers import BOT_USER, FakeSlack, connect, join, send_event, slack_settings

CHANNEL = {"id": "C0WEB", "name": "website", "is_private": False, "is_member": True}
THREAD = "1700000100.000100"
PEOPLE = {
    "U0OWNER": {"id": "U0OWNER", "profile": {"email": "owner@example.com"}},
    "U0WHO": {"id": "U0WHO", "profile": {"email": "someone@elsewhere.com"}},
}


@pytest.fixture
def settings(settings):
    return slack_settings(settings)


@pytest.fixture
def slack(app):
    fake = FakeSlack()
    fake.channels = [CHANNEL]
    fake.users = PEOPLE
    app.state.slack_transport = fake.transport
    return fake


@pytest.fixture
def project(owner_client, slack, app):
    connect(app, owner_client, slack)
    project_id = setup_team(owner_client)
    owner_client.put(f"/api/projects/{project_id}/slack-channel", json={"channel_id": CHANNEL["id"]})
    return project_id


def event(kind, text, ts, *, thread_ts=THREAD, user="U0OWNER", **extra):
    body = {"type": kind, "user": user, "text": text, "ts": ts, "channel": CHANNEL["id"], **extra}
    if thread_ts:
        body["thread_ts"] = thread_ts
    return {"type": "event_callback", "team_id": "T0TEAM", "event_id": f"Ev{kind}{ts}", "event": body}


@pytest.fixture
def thread(owner_client, stub, project):
    """A conversation started in Slack: @ceo answered in the thread. Returns the thread's id."""
    stub.script("Hi, what do you need?")
    send_event(owner_client, event("app_mention", f"<@{BOT_USER}> @ceo hello", THREAD, thread_ts=None))
    thread_id = messages(owner_client, project)[-1]["slack_thread_id"]
    assert thread_id is not None
    return thread_id


def test_a_reply_in_slack_appears_in_the_chat(owner_client, slack, stub, project, thread):
    stub.script("The pricing page is next.")
    send_event(owner_client, event("message", "@ceo what about pricing?", "1700000200.000100"))
    chat = messages(owner_client, project)
    assert chat[-2]["content"] == "@ceo what about pricing?" and chat[-2]["slack_thread_id"] == thread
    assert chat[-1]["content"] == "The pricing page is next." and chat[-1]["slack_thread_id"] == thread
    assert slack.called("chat.postMessage")[-1]["text"] == "The pricing page is next."


def test_a_reply_without_an_agent_is_kept_without_an_answer(owner_client, slack, project, thread):
    before = len(slack.called("chat.postMessage"))
    send_event(owner_client, event("message", "thanks, looks good", "1700000200.000100"))
    assert messages(owner_client, project)[-1]["content"] == "thanks, looks good"
    assert len(slack.called("chat.postMessage")) == before  # nothing echoed back


def test_a_reply_on_the_web_appears_in_the_slack_thread(owner_client, slack, stub, project, thread):
    stub.script("Sure, starting now.")
    r = owner_client.post(f"/api/projects/{project}/messages",
                          json={"content": "@ceo please start the pricing page", "slack_thread_id": thread})
    assert r.status_code == 201 and r.json()["slack_thread_id"] == thread
    sent = slack.called("chat.postMessage")[-2:]
    assert [p["thread_ts"] for p in sent] == [THREAD, THREAD]
    assert sent[0]["text"] == "*owner* (in AgentDesk): @ceo please start the pricing page"
    assert sent[1]["text"] == "Sure, starting now."


def test_web_messages_outside_a_thread_stay_on_the_web(owner_client, slack, stub, project, thread):
    before = len(slack.called("chat.postMessage"))
    stub.script("Done.")
    owner_client.post(f"/api/projects/{project}/messages", json={"content": "@ceo quick one"})
    assert len(slack.called("chat.postMessage")) == before


def test_a_mention_in_the_thread_is_added_once(owner_client, slack, stub, project, thread):
    stub.script("Once.")
    text = f"<@{BOT_USER}> @ceo again"
    send_event(owner_client, event("message", text, "1700000300.000100"))  # Slack sends both events
    send_event(owner_client, event("app_mention", text, "1700000300.000100"))
    assert [m["content"] for m in messages(owner_client, project)].count("@ceo again") == 1


def test_edits_bots_strangers_and_other_threads_are_left_out(owner_client, slack, project, thread):
    count = len(messages(owner_client, project))
    send_event(owner_client, event("message", "edited", "1700000400.000100", subtype="message_changed"))
    send_event(owner_client, event("message", "a bot", "1700000401.000100", bot_id="B0X"))
    send_event(owner_client, event("message", "who am I", "1700000402.000100", user="U0WHO"))
    send_event(owner_client, event("message", "elsewhere", "1700000403.000100", thread_ts="1600000000.000100"))
    send_event(owner_client, event("message", "top level", "1700000404.000100", thread_ts=None))
    assert len(messages(owner_client, project)) == count
    assert slack.called("chat.postEphemeral") == []  # no note for each passing message


def test_a_thread_from_another_project_is_refused(owner_client, slack, project, thread):
    other = owner_client.post("/api/projects", json={"name": "Ops"}).json()["id"]
    r = owner_client.post(f"/api/projects/{other}/messages", json={"content": "hi", "slack_thread_id": thread})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "slack_thread_id"


def test_members_can_reply_in_a_thread_from_the_web(owner_client, slack, stub, project, thread, app):
    with join(app, owner_client, "max@example.com") as member:
        r = member.post(f"/api/projects/{project}/messages", json={"content": "noted", "slack_thread_id": thread})
        assert r.status_code == 201
    assert slack.called("chat.postMessage")[-1]["text"] == "*max* (in AgentDesk): noted"
