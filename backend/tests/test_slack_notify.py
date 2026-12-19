"""AD-61: new approvals and finished workflow runs are posted to a Slack notify channel, once each."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import Agent, Approval, Project, SlackInstall, WorkflowRun, utcnow
from app.slack import notify
from tests.chat_helpers import setup_team
from tests.slack_helpers import PUBLIC_URL, FakeSlack, connect, join, slack_settings
from tests.test_slack_approvals import buttons, note, press

ALERTS = {"id": "C0ALERTS", "name": "alerts", "is_private": False, "is_member": False}
PEOPLE = {"U0OWNER": {"id": "U0OWNER", "profile": {"email": "owner@example.com"}}}


@pytest.fixture
def settings(settings):
    return slack_settings(settings)


@pytest.fixture
def slack(app):
    fake = FakeSlack()
    fake.channels = [ALERTS]
    fake.users = PEOPLE
    app.state.slack_transport = fake.transport
    return fake


@pytest.fixture
def project(owner_client, slack, app):
    connect(app, owner_client, slack)
    return setup_team(owner_client)


@pytest.fixture
def notifying(owner_client, project):
    r = owner_client.put("/api/slack/notify-channel", json={"channel_id": ALERTS["id"]})
    assert r.status_code == 200, r.text
    return project


def ask(app, project_id, description="publish the pricing page", *, age=timedelta(0)) -> int:
    with app.state.db.SessionLocal() as db:
        ceo = db.scalars(select(Agent).where(Agent.project_id == project_id, Agent.handle == "ceo")).one()
        approval = Approval(project_id=project_id, description=description, requested_by_agent_id=ceo.id,
                            created_at=utcnow() - age)
        db.add(approval)
        db.commit()
        return approval.id


def finished(app, project_id, status="done", *, test=False, output="Posted as #42", error="") -> int:
    with app.state.db.SessionLocal() as db:
        run = WorkflowRun(project_id=project_id, workflow_name="publish", definition='{"steps": []}', status=status,
                          test=test, output=output, error=error, finished_at=utcnow())
        db.add(run)
        db.commit()
        return run.id


def posts(slack):
    return [p for p in slack.called("chat.postMessage") if p["channel"] == ALERTS["id"]]


def test_picking_a_notify_channel_joins_it_and_shows_on_the_status(owner_client, slack, notifying):
    assert slack.called("conversations.join")[-1]["channel"] == ALERTS["id"]
    status = owner_client.get("/api/slack").json()
    assert status["notify_channel_id"] == ALERTS["id"] and status["notify_channel_name"] == "alerts"


def test_a_new_approval_is_posted_once_with_buttons(owner_client, slack, app, notifying):
    approval_id = ask(app, notifying)
    assert notify.tick(app.state) == 1
    assert notify.tick(app.state) == 0  # once

    [post] = posts(slack)
    assert post["text"] == "@ceo in *Website* asks for approval: publish the pricing page"
    assert buttons(post["blocks"]) == ["approve", "reject"]
    assert post["blocks"][-1]["elements"][0]["value"] == str(approval_id)


def test_deciding_updates_the_notify_post(owner_client, slack, app, stub, notifying):
    approval_id = ask(app, notifying)
    notify.tick(app.state)
    stub.script("Published.")
    press(owner_client, approval_id, "approve")

    [update] = [u for u in slack.called("chat.update") if u["channel"] == ALERTS["id"]]
    assert buttons(update["blocks"]) == [] and note(update["blocks"]) == "Approved by *owner* in Slack"


def test_deciding_on_the_web_updates_it_too(owner_client, slack, app, stub, notifying):
    approval_id = ask(app, notifying)
    notify.tick(app.state)
    stub.script("Published.")
    assert owner_client.post(f"/api/approvals/{approval_id}/reject").status_code == 200

    [update] = [u for u in slack.called("chat.update") if u["channel"] == ALERTS["id"]]
    assert buttons(update["blocks"]) == [] and "Rejected" in note(update["blocks"])


def test_nothing_from_before_the_channel_was_picked_is_posted(owner_client, slack, app, project):
    ask(app, project, "an old ask", age=timedelta(hours=1))
    with app.state.db.SessionLocal() as db:
        db.add(WorkflowRun(project_id=project, workflow_name="old", definition="{}", status="done",
                           finished_at=utcnow() - timedelta(hours=1)))
        db.commit()
    owner_client.put("/api/slack/notify-channel", json={"channel_id": ALERTS["id"]})
    assert notify.tick(app.state) == 0


def test_decided_approvals_are_not_posted(owner_client, slack, app, notifying):
    approval_id = ask(app, notifying)
    with app.state.db.SessionLocal() as db:
        db.get(Approval, approval_id).status = "approved"
        db.commit()
    assert notify.tick(app.state) == 0


def test_finished_workflow_runs_are_posted_but_test_runs_are_not(owner_client, slack, app, notifying):
    finished(app, notifying, "done")
    finished(app, notifying, "failed", error="The webhook answered 500.")
    finished(app, notifying, "done", test=True)
    with app.state.db.SessionLocal() as db:  # still running: not yet
        db.add(WorkflowRun(project_id=notifying, workflow_name="slow", definition="{}", status="running"))
        db.commit()
    assert notify.tick(app.state) == 2

    done, failed = (p["text"] for p in posts(slack))
    assert done == "Workflow *publish* in *Website* finished.\nPosted as #42"
    assert failed == "Workflow *publish* in *Website* failed: The webhook answered 500."
    assert notify.tick(app.state) == 0


def test_a_run_links_to_its_page():
    run = WorkflowRun(id=7, project_id=3, workflow_id=5, workflow_name="publish", status="done", output="")

    class Db:
        def get(self, model, _):
            return Project(name="Blog")

    assert notify.run_text(Db(), run, PUBLIC_URL).endswith(f"<{PUBLIC_URL}/projects/3/workflows/5/runs|See the run>")


def test_a_dead_token_marks_slack_broken_and_stops(owner_client, slack, app, notifying):
    ask(app, notifying)
    ask(app, notifying, "a second ask")
    slack.replies["chat.postMessage"] = {"ok": False, "error": "token_revoked"}
    assert notify.tick(app.state) == 0
    assert len(slack.called("chat.postMessage")) == 1
    assert owner_client.get("/api/slack").json()["status"] == "broken"


def test_a_failed_post_is_not_retried_forever(owner_client, slack, app, notifying):
    ask(app, notifying)
    slack.replies["chat.postMessage"] = {"ok": False, "error": "not_in_channel"}
    notify.tick(app.state)
    notify.tick(app.state)
    assert len(slack.called("chat.postMessage")) == 1


def test_clearing_the_channel_turns_it_off(owner_client, slack, app, notifying):
    r = owner_client.put("/api/slack/notify-channel", json={"channel_id": None})
    assert r.status_code == 200 and r.json()["channel_id"] is None
    ask(app, notifying)
    assert notify.tick(app.state) == 0
    with app.state.db.SessionLocal() as db:
        assert db.scalars(select(SlackInstall)).one().notify_since is None


def test_members_cannot_pick_the_channel(owner_client, app, project):
    member = join(app, owner_client, "max@example.com")
    assert member.put("/api/slack/notify-channel", json={"channel_id": ALERTS["id"]}).status_code == 403

