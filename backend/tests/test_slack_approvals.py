"""AD-59: approve or reject from Slack buttons, with the same rules as the web, recorded in the approval log."""
import json
import time

import pytest
from sqlalchemy import select

from app.models import Approval
from app.slack import verify
from tests.chat_helpers import messages, setup_team
from tests.slack_helpers import BOT_USER, SIGNING_SECRET, FakeSlack, connect, join, send_event, slack_settings

CHANNEL = {"id": "C0WEB", "name": "website", "is_private": False, "is_member": True}
THREAD = "1700000100.000100"
PEOPLE = {
    "U0OWNER": {"id": "U0OWNER", "profile": {"email": "owner@example.com"}},
    "U0MAX": {"id": "U0MAX", "profile": {"email": "max@example.com"}},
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


@pytest.fixture
def card(owner_client, slack, stub, project):
    """@ceo asks for an approval in a Slack thread. Returns the approval's id."""
    stub.script("Draft is ready.\nApproval needed: publish the pricing page")
    send_event(owner_client, {"type": "event_callback", "team_id": "T0TEAM", "event_id": "Ev1", "event": {
        "type": "app_mention", "user": "U0OWNER", "text": f"<@{BOT_USER}> @ceo write the pricing page",
        "ts": THREAD, "channel": CHANNEL["id"],
    }})
    [approval] = owner_client.get(f"/api/projects/{project}/approvals").json()
    return approval["id"]


def press(client, approval_id, action="approve", user="U0OWNER", *, secret=SIGNING_SECRET):
    payload = {
        "type": "block_actions", "team": {"id": "T0TEAM"}, "user": {"id": user}, "channel": {"id": CHANNEL["id"]},
        "message": {"ts": "1700000002.000100", "thread_ts": THREAD},
        "actions": [{"action_id": action, "value": str(approval_id), "type": "button"}],
        "response_url": "https://hooks.slack.com/actions/T0TEAM/1/abc",
    }
    from urllib.parse import urlencode

    body = urlencode({"payload": json.dumps(payload)}).encode()
    ts = str(int(time.time()))
    saved = dict(client.cookies)
    client.cookies.clear()
    try:
        return client.post("/api/slack/interactions", content=body, headers={
            "content-type": "application/x-www-form-urlencoded", "x-slack-request-timestamp": ts,
            "x-slack-signature": verify.sign(secret, ts, body), "host": "desk.example.com",
        })
    finally:
        for k, v in saved.items():
            client.cookies.set(k, v)


def card_post(slack):
    return next(p for p in slack.called("chat.postMessage") if p.get("blocks"))


def buttons(blocks):
    return [e["action_id"] for b in blocks if b["type"] == "actions" for e in b["elements"]]


def note(block_list):
    return " ".join(e["text"] for b in block_list if b["type"] == "context" for e in b["elements"])


def test_the_card_in_slack_has_approve_and_reject_buttons(slack, card):
    posted = card_post(slack)
    assert posted["thread_ts"] == THREAD and "publish the pricing page" in posted["text"]
    assert buttons(posted["blocks"]) == ["approve", "reject"]
    assert {e["value"] for b in posted["blocks"] if b["type"] == "actions" for e in b["elements"]} == {str(card)}


def test_approving_in_slack_is_recorded_and_the_agent_carries_on(owner_client, slack, stub, card, project, app):
    stub.script("Published.")
    assert press(owner_client, card).status_code == 200

    [logged] = owner_client.get("/api/approvals").json()  # the approval log
    assert logged["status"] == "approved" and logged["decided_via"] == "slack"
    assert logged["decided_by_email"] == "owner@example.com"

    [update] = slack.called("chat.update")
    assert buttons(update["blocks"]) == [] and note(update["blocks"]) == "Approved by *owner* in Slack"

    chat = messages(owner_client, project)
    assert chat[-2]["content"] == "@ceo Approved: publish the pricing page. Go ahead."
    assert chat[-1]["content"] == "Published."
    texts = [p["text"] for p in slack.called("chat.postMessage")]
    assert texts[-1] == "Published." and not any("Approved:" in t for t in texts)  # the card says it already


def test_rejecting_in_slack_stops_the_agent(owner_client, slack, stub, card, project):
    press(owner_client, card, "reject")
    [logged] = owner_client.get("/api/approvals").json()
    assert logged["status"] == "rejected" and logged["decided_via"] == "slack"
    assert note(slack.called("chat.update")[0]["blocks"]) == "Rejected by *owner* in Slack"
    assert messages(owner_client, project)[-1]["content"].startswith("Rejected")


def test_members_cannot_decide_from_slack(owner_client, slack, card, app):
    with join(app, owner_client, "max@example.com"):
        press(owner_client, card, user="U0MAX")
    [said] = slack.called("chat.postEphemeral")
    assert said["user"] == "U0MAX" and "owner or admin" in said["text"]
    assert owner_client.get("/api/approvals").json()[0]["status"] == "pending"


def test_people_who_are_not_members_cannot_decide(owner_client, slack, card):
    press(owner_client, card, user="U0WHO")
    assert "invite that email" in slack.called("chat.postEphemeral")[0]["text"]
    assert owner_client.get("/api/approvals").json()[0]["status"] == "pending"


def test_deciding_on_the_web_updates_the_card_and_a_late_press_changes_nothing(owner_client, slack, stub, card):
    stub.script("Published.")
    assert owner_client.post(f"/api/approvals/{card}/reject").status_code == 200
    assert note(slack.called("chat.update")[0]["blocks"]) == "Rejected by *owner* in AgentDesk"
    press(owner_client, card, "approve")
    assert owner_client.get("/api/approvals").json()[0]["status"] == "rejected"
    assert "already rejected" in slack.called("chat.postEphemeral")[0]["text"]


def test_a_request_that_is_gone_says_so(owner_client, slack, card):
    press(owner_client, 999999)
    assert "isn't in AgentDesk" in slack.called("chat.postEphemeral")[0]["text"]


def test_only_presses_signed_by_slack_count(owner_client, slack, card, app):
    assert press(owner_client, card, secret="wrong").status_code == 401
    with app.state.db.SessionLocal() as db:
        assert db.scalars(select(Approval.status).execution_options(unscoped=True)).one() == "pending"


def test_web_decisions_record_who_and_where(owner_client, stub, project):
    stub.script("Draft is ready.\nApproval needed: send the newsletter")
    owner_client.post(f"/api/projects/{project}/messages", json={"content": "@ceo draft it"})
    [approval] = owner_client.get("/api/approvals").json()
    decided = owner_client.post(f"/api/approvals/{approval['id']}/approve").json()
    assert decided["decided_via"] == "web" and decided["decided_by_email"] == "owner@example.com"
