"""AD-156: a Discord bot connected to a workspace, channels linked to projects, and Discord's signed calls."""
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import select

from app.models import DiscordInstall
from tests.chat_helpers import setup_team
from tests.discord_helpers import (
    APP_ID,
    BOT_TOKEN,
    GENERAL,
    GUILD,
    LAUNCH,
    OTHER_GUILD,
    VOICE,
    FakeDiscord,
    command,
    connect,
    discord_settings,
    send_interaction,
)
from tests.slack_helpers import join


@pytest.fixture
def settings(settings):
    return discord_settings(settings)


@pytest.fixture
def discord(app):
    fake = FakeDiscord()
    app.state.discord_transport = fake.transport
    return fake


def test_a_signed_ping_from_discord_gets_a_pong(client, discord):
    r = send_interaction(client, {"type": 1})
    assert r.status_code == 200 and r.json() == {"type": 1}


def test_only_requests_signed_by_discord_are_taken(client, discord):
    assert send_interaction(client, {"type": 1}, signer=Ed25519PrivateKey.generate()).status_code == 401
    assert send_interaction(client, {"type": 1}, ts=str(int(time.time()) - 600)).status_code == 401
    r = client.post("/api/discord/interactions", content=b'{"type":1}', headers={
        "content-type": "application/json", "host": "desk.example.com"})
    assert r.status_code == 401


def test_without_the_bots_details_discord_is_not_set_up(owner_client, app):
    app.state.settings = app.state.settings.model_copy(update={"discord_bot_token": None})
    status = owner_client.get("/api/discord").json()
    assert status["configured"] is False and status["connected"] is False and status["invite_url"] == ""
    assert owner_client.put("/api/discord/server", json={"guild_id": GUILD["id"]}).json()["error"]["code"] == "discord_not_configured"
    assert send_interaction(owner_client, {"type": 1}).status_code == 404


def test_the_owner_adds_the_bot_then_picks_the_server_and_it_shows_as_active(owner_client, discord):
    status = owner_client.get("/api/discord").json()
    assert status["configured"] and not status["connected"] and status["can_manage"]
    assert f"client_id={APP_ID}" in status["invite_url"] and "applications.commands" in status["invite_url"]

    servers = owner_client.get("/api/discord/servers").json()
    assert [s["name"] for s in servers] == ["Acme HQ", "Side project"] and not any(s["taken"] for s in servers)

    status = connect(owner_client)
    assert status["connected"] and status["status"] == "active" and status["guild_name"] == "Acme HQ"
    [registered] = discord.called("POST", rf"/applications/{APP_ID}/guilds/{GUILD['id']}/commands")
    assert registered["name"] == "agentdesk"
    assert all(auth == f"Bot {BOT_TOKEN}" for *_, auth in discord.calls)


def test_a_server_the_bot_is_not_in_cannot_be_picked(owner_client, discord):
    r = owner_client.put("/api/discord/server", json={"guild_id": "2200000000000000099"})
    assert r.status_code == 422 and "isn't in that Discord server" in r.json()["error"]["message"]


def test_one_discord_server_belongs_to_one_workspace(owner_client, discord, app):
    connect(owner_client)
    other = join(app, owner_client, "admin@example.com", "admin")
    assert other.post("/api/workspaces", json={"name": "Second"}).status_code == 201  # and switches to it
    other.headers["X-CSRF-Token"] = other.cookies.get("agentdesk_csrf")
    assert other.put("/api/discord/server", json={"guild_id": GUILD["id"]}).status_code == 409
    servers = {s["id"]: s for s in other.get("/api/discord/servers").json()}
    assert servers[GUILD["id"]]["taken"] and not servers[OTHER_GUILD["id"]]["taken"]
    assert connect(other, OTHER_GUILD["id"])["guild_name"] == "Side project"


def test_only_owners_and_admins_change_the_connection(owner_client, discord, app):
    member = join(app, owner_client, "member@example.com")
    assert member.get("/api/discord").json()["can_manage"] is False
    assert member.put("/api/discord/server", json={"guild_id": GUILD["id"]}).status_code == 403
    assert member.get("/api/discord/servers").status_code == 403
    connect(owner_client)
    assert member.delete("/api/discord").status_code == 403


def test_text_channels_are_linked_to_projects(owner_client, discord):
    connect(owner_client)
    project = setup_team(owner_client)
    channels = owner_client.get("/api/discord/channels").json()
    assert [c["name"] for c in channels] == ["general", "launch"]  # the voice channel isn't offered

    r = owner_client.put(f"/api/projects/{project}/discord-channel", json={"channel_id": GENERAL["id"]})
    assert r.status_code == 200 and r.json()["channel_name"] == "general"
    assert {c["id"]: c["project_id"] for c in owner_client.get("/api/discord/channels").json()}[GENERAL["id"]] == project

    second = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    r = owner_client.put(f"/api/projects/{second}/discord-channel", json={"channel_id": GENERAL["id"]})
    assert r.status_code == 409 and "already linked" in r.json()["error"]["message"]
    voice = owner_client.put(f"/api/projects/{second}/discord-channel", json={"channel_id": VOICE["id"]})
    assert voice.status_code == 422

    assert owner_client.put(f"/api/projects/{project}/discord-channel", json={"channel_id": LAUNCH["id"]}).status_code == 200
    assert owner_client.put(f"/api/projects/{project}/discord-channel", json={"channel_id": None}).json() is None
    assert all(c["project_id"] is None for c in owner_client.get("/api/discord/channels").json())


def test_the_command_says_where_a_channel_talks_to(owner_client, discord):
    connect(owner_client)
    project = setup_team(owner_client)
    owner_client.put(f"/api/projects/{project}/discord-channel", json={"channel_id": GENERAL["id"]})
    linked = send_interaction(owner_client, command("ask", message="@ceo hi")).json()
    assert linked["type"] == 4 and linked["data"]["flags"] == 64
    unlinked = send_interaction(owner_client, command("ask", channel=LAUNCH["id"], message="@ceo hi")).json()
    assert "isn't linked" in unlinked["data"]["content"]
    stranger = send_interaction(owner_client, command("ask", guild=OTHER_GUILD["id"], message="@ceo hi")).json()
    assert "isn't connected" in stranger["data"]["content"]


def test_a_reset_bot_token_shows_the_connection_as_broken(owner_client, discord, app):
    connect(owner_client)
    discord.replies[("GET", f"/guilds/{GUILD['id']}/channels")] = (401, {"code": 0, "message": "401: Unauthorized"})
    assert owner_client.get("/api/discord/channels").json()["error"]["code"] == "discord_broken"
    status = owner_client.get("/api/discord").json()
    assert status["status"] == "broken" and "401" in status["error"]
    del discord.replies[("GET", f"/guilds/{GUILD['id']}/channels")]
    assert connect(owner_client)["status"] == "active"  # connecting again fixes it


def test_disconnecting_removes_the_command_and_the_links(owner_client, discord, app):
    connect(owner_client)
    project = setup_team(owner_client)
    owner_client.put(f"/api/projects/{project}/discord-channel", json={"channel_id": GENERAL["id"]})
    assert owner_client.delete("/api/discord").status_code == 204
    assert discord.called("PUT", rf"/applications/{APP_ID}/guilds/{GUILD['id']}/commands") == [[]]
    assert owner_client.get("/api/discord").json()["connected"] is False
    assert owner_client.get("/api/discord/channels").json() == []
    with app.state.db.SessionLocal() as db:
        assert db.scalars(select(DiscordInstall).execution_options(unscoped=True)).all() == []
