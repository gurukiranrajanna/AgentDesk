"""AD-157: /agentdesk ask in a linked Discord channel goes to the same router as the web chat, and the agents'
replies come back in Discord. Members link their Discord account once with a code."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import DiscordLinkCode, DiscordRequest, Message
from tests.chat_helpers import messages, post, setup_team
from tests.discord_helpers import (
    APP_ID,
    GENERAL,
    LAUNCH,
    FakeDiscord,
    command,
    connect,
    discord_settings,
    send_interaction,
)
from tests.slack_helpers import join

OWNER_DISCORD = "6600000000000000001"
WEBHOOK = rf"/webhooks/{APP_ID}/interaction-token-1"


@pytest.fixture
def settings(settings):
    return discord_settings(settings)


@pytest.fixture
def discord(app):
    fake = FakeDiscord()
    app.state.discord_transport = fake.transport
    return fake


@pytest.fixture
def project(owner_client, discord):
    connect(owner_client)
    project_id = setup_team(owner_client)
    r = owner_client.put(f"/api/projects/{project_id}/discord-channel", json={"channel_id": GENERAL["id"]})
    assert r.status_code == 200, r.text
    return project_id


def link_account(client, discord_user=OWNER_DISCORD, username="pat"):
    code = client.post("/api/discord/link-code").json()["code"]
    payload = command("link", code=code, user=discord_user)
    payload["member"]["user"]["username"] = username
    return send_interaction(client, payload).json()


@pytest.fixture
def linked(owner_client, project):
    reply = link_account(owner_client)
    assert "Linked" in reply["data"]["content"], reply
    return project


def originals(discord):
    return discord.called("PATCH", WEBHOOK + "/messages/@original")


def test_an_at_cto_message_in_discord_gets_the_same_reply_as_on_the_web(owner_client, discord, stub, linked):
    stub.script("Use Postgres for the launch.")
    assert post(owner_client, linked, "@cto which database?")
    web_reply = messages(owner_client, linked)[-1]

    stub.script("Use Postgres for the launch.")
    r = send_interaction(owner_client, command("ask", message="@cto which database?"))
    assert r.status_code == 200 and r.json() == {"type": 5}  # "thinking..." first

    chat = messages(owner_client, linked)
    asked, answered = chat[-2], chat[-1]
    assert asked["content"] == "@cto which database?" and asked["sender_type"] == "user"
    assert answered["content"] == web_reply["content"] and answered["agent_id"] == web_reply["agent_id"]

    [reply] = originals(discord)  # the answer replaces "thinking..."; the question isn't posted again
    assert reply["content"].startswith("> @cto which database?\n")
    assert reply["content"].endswith(":** Use Postgres for the launch.") and reply["content"].count("**") == 2
    assert reply["allowed_mentions"] == {"parse": []}


def test_the_message_is_theirs(owner_client, discord, stub, linked, app):
    stub.script("On it.")
    send_interaction(owner_client, command("ask", message="@ceo start"))
    me = owner_client.get("/api/auth/me").json()["id"]
    with app.state.db.SessionLocal() as db:
        asked = db.scalar(select(Message).where(Message.sender_type == "user").execution_options(unscoped=True))
        assert asked.user_id == me and asked.discord_message_id == "command"


def test_a_handoff_sends_each_reply_as_its_own_message(owner_client, discord, stub, linked):
    stub.script("@se1 please build the login form", "Built it.")
    send_interaction(owner_client, command("ask", message="@cto plan the login"))
    assert len(originals(discord)) == 1
    [follow_up] = discord.called("POST", WEBHOOK)
    assert follow_up["content"].endswith("Built it.")


def test_a_long_reply_is_split_to_fit_discord(owner_client, discord, stub, linked):
    stub.script("\n".join(f"Line {i} " + "x" * 90 for i in range(60)))
    send_interaction(owner_client, command("ask", message="@ceo write a lot"))
    sent = originals(discord) + discord.called("POST", WEBHOOK)
    assert len(sent) >= 3 and all(len(m["content"]) <= 2000 for m in sent)


def test_after_fifteen_minutes_the_bot_posts_in_the_channel(owner_client, discord, stub, linked):
    discord.replies[("PATCH", "/webhooks/" + APP_ID + "/interaction-token-1/messages/@original")] = (
        404, {"code": 10015, "message": "Unknown Webhook"})
    stub.script("Late, but here.")
    send_interaction(owner_client, command("ask", message="@ceo hello"))
    [posted] = discord.called("POST", rf"/channels/{GENERAL['id']}/messages")
    assert posted["content"].endswith("Late, but here.")


def test_an_account_that_isnt_linked_gets_told_how(owner_client, discord, project):
    r = send_interaction(owner_client, command("ask", message="@ceo hi")).json()
    assert r["type"] == 4 and r["data"]["flags"] == 64 and "/agentdesk link" in r["data"]["content"]
    assert messages(owner_client, project) == []


def test_a_message_without_an_agent_gets_a_hint(owner_client, discord, linked):
    r = send_interaction(owner_client, command("ask", message="hello there")).json()
    assert "@ceo" in r["data"]["content"] and "@cto" in r["data"]["content"]
    assert messages(owner_client, linked) == []


def test_an_unlinked_channel_gets_a_note(owner_client, discord, linked):
    r = send_interaction(owner_client, command("ask", channel=LAUNCH["id"], message="@ceo hi")).json()
    assert "isn't linked" in r["data"]["content"]


def test_discord_mention_codes_are_spelled_out(owner_client, discord, stub, linked):
    stub.script("Sure.")
    payload = command("ask", message="@ceo ask <@555> in <#3300000000000000002>")
    payload["data"]["resolved"] = {"users": {"555": {"username": "sam"}},
                                   "channels": {"3300000000000000002": {"name": "launch"}}}
    send_interaction(owner_client, payload)
    assert messages(owner_client, linked)[-2]["content"] == "@ceo ask sam in #launch"


def test_the_same_interaction_is_handled_once(owner_client, discord, stub, linked):
    stub.script("Once.")
    payload = command("ask", message="@ceo hi")
    send_interaction(owner_client, payload)
    again = send_interaction(owner_client, payload).json()
    assert again["type"] == 4 and len(messages(owner_client, linked)) == 2


def test_a_link_code_works_once_and_expires(owner_client, discord, project, app):
    code = owner_client.post("/api/discord/link-code").json()["code"]
    assert send_interaction(owner_client, command("link", code=code.lower().replace("-", ""))).json()[
        "data"]["content"].startswith("Linked")
    again = send_interaction(owner_client, command("link", code=code, user="6600000000000000009")).json()
    assert "isn't right" in again["data"]["content"]
    assert owner_client.get("/api/discord/me").json() == {"linked": True, "discord_username": "pat"}

    code = owner_client.post("/api/discord/link-code").json()["code"]
    with app.state.db.SessionLocal() as db:
        row = db.scalar(select(DiscordLinkCode).execution_options(unscoped=True))
        row.expires_at -= timedelta(minutes=11)
        db.commit()
    late = send_interaction(owner_client, command("link", code=code, user="6600000000000000009")).json()
    assert "expired" in late["data"]["content"]


def test_each_member_speaks_as_themselves_with_their_role(owner_client, discord, stub, linked, app):
    member = join(app, owner_client, "member@example.com")
    link_account(member, discord_user="6600000000000000002", username="sam")
    stub.script("Hi Sam.")
    send_interaction(owner_client, command("ask", message="@ceo hi", user="6600000000000000002",
                                           token="interaction-token-2"))
    sam = member.get("/api/auth/me").json()["id"]
    with app.state.db.SessionLocal() as db:
        asked = db.scalars(select(Message).where(Message.sender_type == "user").execution_options(unscoped=True)).all()
        assert [m.user_id for m in asked] == [sam]


def test_someone_removed_from_the_workspace_can_no_longer_ask(owner_client, discord, linked, app):
    member = join(app, owner_client, "member@example.com")
    link_account(member, discord_user="6600000000000000002")
    member_id = member.get("/api/auth/me").json()["id"]
    assert owner_client.delete(f"/api/workspace/members/{member_id}").status_code in (200, 204)
    r = send_interaction(owner_client, command("ask", message="@ceo hi", user="6600000000000000002")).json()
    assert "no longer in this AgentDesk workspace" in r["data"]["content"]


def test_unlinking_stops_messages_coming_in_as_you(owner_client, discord, linked):
    assert owner_client.delete("/api/discord/me").status_code == 204
    assert owner_client.get("/api/discord/me").json()["linked"] is False
    r = send_interaction(owner_client, command("ask", message="@ceo hi")).json()
    assert "/agentdesk link" in r["data"]["content"]


def test_the_interaction_token_is_stored_encrypted(owner_client, discord, stub, linked, app):
    stub.script("Ok.")
    send_interaction(owner_client, command("ask", message="@ceo hi"))
    with app.state.db.SessionLocal() as db:
        request = db.scalar(select(DiscordRequest).execution_options(unscoped=True))
        assert "interaction-token-1" not in request.encrypted_token
        assert app.state.cipher.decrypt(request.encrypted_token) == "interaction-token-1"
