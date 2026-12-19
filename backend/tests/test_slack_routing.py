"""AD-58: an @mention in a linked Slack channel goes to the same router as the web chat, and the agents'
replies come back in a thread under it."""
import time

import pytest
from sqlalchemy import select

from app.models import Message, SlackInstall, SlackThread
from tests.chat_helpers import messages, post, setup_team
from tests.slack_helpers import BOT_USER, FakeSlack, connect, join, send_event, slack_settings

CHANNEL = {"id": "C0WEB", "name": "website", "is_private": False, "is_member": False}
OTHER = {"id": "C0OPS", "name": "ops", "is_private": False, "is_member": True}
SECRET_ROOM = {"id": "G0HR", "name": "hr", "is_private": True, "is_member": False}
OWNER_SLACK = {"id": "U0OWNER", "profile": {"email": "Owner@Example.com"}}
STRANGER = {"id": "U0WHO", "profile": {"email": "someone@elsewhere.com"}}


@pytest.fixture
def settings(settings):
    return slack_settings(settings)


@pytest.fixture
def slack(app):
    fake = FakeSlack()
    fake.channels = [CHANNEL, OTHER, SECRET_ROOM]
    fake.users = {u["id"]: u for u in (OWNER_SLACK, STRANGER)}
    app.state.slack_transport = fake.transport
    return fake


@pytest.fixture
def project(owner_client, slack, app):
    connect(app, owner_client, slack)
    project_id = setup_team(owner_client)
    r = owner_client.put(f"/api/projects/{project_id}/slack-channel", json={"channel_id": CHANNEL["id"]})
    assert r.status_code == 200, r.text
    return project_id


def mention(text, *, user="U0OWNER", ts="1700000100.000100", thread_ts=None, channel=CHANNEL["id"], event_id=None,
            **extra):
    event = {"type": "app_mention", "user": user, "text": text, "ts": ts, "channel": channel, **extra}
    if thread_ts:
        event["thread_ts"] = thread_ts
    return {"type": "event_callback", "team_id": "T0TEAM", "event_id": event_id or f"Ev{ts}", "event": event}


def posted(slack):
    return slack.called("chat.postMessage")


def test_an_at_ceo_message_in_slack_gets_the_same_reply_as_on_the_web(owner_client, slack, stub, project):
    stub.script("Here's the plan for launch week.")
    assert post(owner_client, project, "@ceo what's next?")
    web_reply = messages(owner_client, project)[-1]

    stub.script("Here's the plan for launch week.")
    r = send_event(owner_client, mention(f"<@{BOT_USER}> @ceo what's next?"))
    assert r.status_code == 200

    chat = messages(owner_client, project)
    asked, answered = chat[-2], chat[-1]
    assert asked["content"] == "@ceo what's next?" and asked["sender_type"] == "user"
    assert answered["content"] == web_reply["content"] and answered["agent_id"] == web_reply["agent_id"]

    [reply] = posted(slack)  # the question came from Slack, so only the answer goes back
    assert reply["channel"] == CHANNEL["id"] and reply["thread_ts"] == "1700000100.000100"
    assert reply["text"] == "Here's the plan for launch week." and reply["username"]


def test_the_message_is_theirs_and_the_thread_is_remembered(owner_client, slack, stub, project, app):
    stub.script("On it.", "Still on it.")
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo start"))
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo and then?", ts="1700000200.000100",
                                     thread_ts="1700000100.000100"))
    with app.state.db.SessionLocal() as db:
        threads = db.scalars(select(SlackThread).execution_options(unscoped=True)).all()
        assert len(threads) == 1 and threads[0].project_id == project
        users = db.scalars(select(Message.user_id).where(Message.sender_type == "user")
                           .execution_options(unscoped=True)).all()
        assert len(set(users)) == 1 and users[0] is not None
    assert [p["thread_ts"] for p in posted(slack)] == ["1700000100.000100"] * 2


def test_slack_formatting_is_turned_into_chat_text_and_back(owner_client, slack, stub, project):
    stub.script("**Done.** See [the doc](https://example.com/doc) & <tell> me")
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo look at <https://example.com|this> &amp; reply"))
    assert messages(owner_client, project)[-2]["content"] == "@ceo look at this (https://example.com) & reply"
    assert posted(slack)[0]["text"] == "*Done.* See <https://example.com/doc|the doc> &amp; &lt;tell&gt; me"


def test_an_unlinked_channel_gets_a_private_note(owner_client, slack, project):
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo hi", channel=OTHER["id"]))
    [note] = slack.called("chat.postEphemeral")
    assert note["user"] == "U0OWNER" and "isn't linked" in note["text"]
    assert posted(slack) == [] and len(messages(owner_client, project)) == 0


def test_someone_who_is_not_a_member_gets_a_private_note(owner_client, slack, project):
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo hi", user=STRANGER["id"]))
    [note] = slack.called("chat.postEphemeral")
    assert note["user"] == STRANGER["id"] and "invite that email" in note["text"]
    assert messages(owner_client, project) == []


def test_a_mention_without_an_agent_gets_a_hint(owner_client, slack, project):
    send_event(owner_client, mention(f"<@{BOT_USER}> hello"))
    [note] = slack.called("chat.postEphemeral")
    assert "@ceo" in note["text"] and "@tester" in note["text"]
    assert messages(owner_client, project) == []


def test_a_resent_event_and_a_repeated_message_are_handled_once(owner_client, slack, stub, project):
    stub.script("Once.", "Twice?")
    payload = mention(f"<@{BOT_USER}> @ceo hi")
    send_event(owner_client, payload)
    send_event(owner_client, payload)  # Slack retrying: same event id
    send_event(owner_client, {**payload, "event_id": "EvOther"})  # same message, new event id
    assert len(messages(owner_client, project)) == 2 and len(posted(slack)) == 1


def test_bots_never_start_work(owner_client, slack, project):
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo hi", bot_id="B0OTHER"))
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo hi", user=BOT_USER, ts="1700000300.000100"))
    assert messages(owner_client, project) == []
    assert posted(slack) == [] and slack.called("chat.postEphemeral") == []


def test_only_requests_signed_by_slack_are_taken(owner_client, slack, project):
    assert send_event(owner_client, mention("@ceo hi"), secret="wrong").status_code == 401
    old = str(int(time.time()) - 600)
    assert send_event(owner_client, mention("@ceo hi"), ts=old).status_code == 401
    assert messages(owner_client, project) == []


def test_slack_checking_the_address_gets_its_challenge_back(client, settings):
    r = send_event(client, {"type": "url_verification", "challenge": "abc123"})
    assert r.status_code == 200 and r.json() == {"challenge": "abc123"}


def test_a_revoked_token_marks_the_connection_for_reconnecting(owner_client, slack, stub, project, app):
    stub.script("Hello.")
    slack.replies["chat.postMessage"] = {"ok": False, "error": "token_revoked"}
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo hi"))
    status = owner_client.get("/api/slack").json()
    assert status["status"] == "broken" and status["error"] == "token_revoked"
    assert len(messages(owner_client, project)) == 2  # the chat itself still has the answer
    slack.replies.pop("chat.postMessage")
    send_event(owner_client, mention(f"<@{BOT_USER}> @ceo again", ts="1700000400.000100"))
    assert len(posted(slack)) == 1 and len(messages(owner_client, project)) == 2  # the broken connection isn't used
    with app.state.db.SessionLocal() as db:
        assert db.scalars(select(SlackInstall).execution_options(unscoped=True)).one().status == "broken"


def test_linking_channels(owner_client, slack, project):
    listed = owner_client.get("/api/slack/channels").json()
    assert [c["name"] for c in listed] == ["hr", "ops", "website"]
    assert {c["name"]: c["project_id"] for c in listed} == {"hr": None, "ops": None, "website": project}
    assert slack.called("conversations.join") == [{"channel": CHANNEL["id"]}]  # joined to hear mentions
    assert owner_client.get("/api/slack/links").json() == [
        {"project_id": project, "channel_id": CHANNEL["id"], "channel_name": "website", "bot_in_channel": True}
    ]

    second = owner_client.post("/api/projects", json={"name": "Ops"}).json()["id"]
    r = owner_client.put(f"/api/projects/{second}/slack-channel", json={"channel_id": CHANNEL["id"]})
    assert r.status_code == 409 and "already linked to Website" in r.json()["error"]["message"]

    r = owner_client.put(f"/api/projects/{second}/slack-channel", json={"channel_id": SECRET_ROOM["id"]})
    assert r.status_code == 200 and r.json()["bot_in_channel"] is False  # private: someone has to /invite it
    r = owner_client.put(f"/api/projects/{second}/slack-channel", json={"channel_id": "C0GONE"})
    assert r.status_code == 422

    assert owner_client.put(f"/api/projects/{project}/slack-channel", json={"channel_id": None}).json() is None
    assert [link["channel_id"] for link in owner_client.get("/api/slack/links").json()] == [SECRET_ROOM["id"]]


def test_members_cannot_link_channels(owner_client, slack, project, app):
    with join(app, owner_client, "max@example.com") as member:
        r = member.put(f"/api/projects/{project}/slack-channel", json={"channel_id": None})
        assert r.status_code == 403
        assert member.get("/api/slack/links").status_code == 200


def test_linking_needs_a_connection(owner_client, slack):
    project_id = setup_team(owner_client)
    r = owner_client.put(f"/api/projects/{project_id}/slack-channel", json={"channel_id": CHANNEL["id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "slack_not_connected"
