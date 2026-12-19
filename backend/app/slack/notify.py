"""Slack notifications for approvals and workflow results (AD-61).

An owner or admin picks a notify channel on Settings > Connections. From then on, every few seconds, new
pending approvals are posted there with Approve and Reject buttons (handled as in AD-59), and finished workflow
runs are posted with how they ended. Each is posted once (slack_posts). Approvals already asked in a Slack
thread are not posted again, and nothing from before the channel was picked is posted.
"""
import logging
import threading

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import Agent, Approval, Message, Project, SlackInstall, SlackPost, WorkflowRun
from app.slack.client import SlackError
from app.slack.sync import approval_blocks, client, mark_broken
from app.slack.text import to_slack

log = logging.getLogger(__name__)

APPROVAL, WORKFLOW_RUN = "approval", "workflow_run"
MAX_PER_TICK = 20  # per kind and Slack workspace, so a backlog doesn't hit Slack's rate limits at once


def _unposted(kind: str, ref):
    return ~exists().where(SlackPost.kind == kind, SlackPost.ref_id == ref)


def _in_workspace(project_id_col, ws: int):
    return project_id_col.in_(select(Project.id).where(Project.workspace_id == ws))


def approval_text(db: Session, approval: Approval) -> str:
    project = db.get(Project, approval.project_id)
    agent = db.get(Agent, approval.requested_by_agent_id) if approval.requested_by_agent_id else None
    who = f"@{agent.handle}" if agent else "A workflow"
    return f"{who} in *{to_slack(project.name)}* asks for approval: {to_slack(approval.description)}"


def run_text(db: Session, run: WorkflowRun, public_url: str) -> str:
    project = db.get(Project, run.project_id)
    name = f"*{to_slack(run.workflow_name)}* in *{to_slack(project.name)}*"
    if run.status == "done":
        text = f"Workflow {name} finished."
        if run.output:
            text += f"\n{to_slack(run.output[:1500])}"
    else:
        text = f"Workflow {name} failed: {to_slack(run.error[:500] or 'no reason given')}"
    if public_url and run.workflow_id:
        text += f"\n<{public_url.rstrip('/')}/projects/{run.project_id}/workflows/{run.workflow_id}/runs|See the run>"
    return text


def _post(state, db: Session, install: SlackInstall, kind: str, ref_id: int, text: str,
          blocks: list[dict] | None = None) -> bool:
    """Post once. Returns False if the token is dead, so the caller stops."""
    body = {"channel": install.notify_channel_id, "text": text, "unfurl_links": False, "unfurl_media": False}
    if blocks:
        body["blocks"] = blocks
    ts = ""
    try:
        ts = str(client(state, install).call("chat.postMessage", json=body)["ts"])
    except SlackError as exc:
        if exc.token_dead:
            mark_broken(db, install, exc)
            return False
        log.warning("Slack notification for %s %s not posted: %s", kind, ref_id, exc.code)
    db.add(SlackPost(install_id=install.id, kind=kind, ref_id=ref_id, channel_id=install.notify_channel_id, ts=ts))
    db.commit()  # posted or given up on: either way, once
    return True


def tick(state) -> int:
    """Post what's new to each notify channel. Returns how many posts went out."""
    sent = 0
    public_url = state.settings.public_url
    with state.db.SessionLocal() as db:
        installs = db.scalars(select(SlackInstall).where(
            SlackInstall.status == "active", SlackInstall.notify_channel_id.is_not(None)
        ).execution_options(unscoped=True)).all()
        for install in installs:
            ws, since = install.workspace_id, install.notify_since
            in_thread = exists().where(
                Message.approval_id == Approval.id, Message.sender_type == "system", Message.slack_thread_id.is_not(None)
            )
            approvals = db.scalars(select(Approval).where(
                Approval.status == "pending", Approval.created_at >= since, _in_workspace(Approval.project_id, ws),
                _unposted(APPROVAL, Approval.id), ~in_thread,
            ).order_by(Approval.id).limit(MAX_PER_TICK).execution_options(unscoped=True)).all()
            alive = True
            for approval in approvals:
                text = approval_text(db, approval)
                alive = _post(state, db, install, APPROVAL, approval.id, text, approval_blocks(approval, text))
                if not alive:
                    break
                sent += 1
            if not alive:
                continue
            runs = db.scalars(select(WorkflowRun).where(
                WorkflowRun.status.in_(("done", "failed")), WorkflowRun.test.is_(False),
                WorkflowRun.finished_at >= since, _in_workspace(WorkflowRun.project_id, ws),
                _unposted(WORKFLOW_RUN, WorkflowRun.id),
            ).order_by(WorkflowRun.id).limit(MAX_PER_TICK).execution_options(unscoped=True)).all()
            for run in runs:
                if not _post(state, db, install, WORKFLOW_RUN, run.id, run_text(db, run, public_url)):
                    break
                sent += 1
    return sent


def refresh_post(state, approval_id: int) -> None:
    """A decided approval's post in the notify channel loses its buttons and says who decided."""
    with state.db.SessionLocal() as db:
        post = db.scalar(select(SlackPost).where(
            SlackPost.kind == APPROVAL, SlackPost.ref_id == approval_id, SlackPost.ts != ""
        ).execution_options(unscoped=True))
        approval = db.get(Approval, approval_id, execution_options={"unscoped": True}) if post else None
        install = db.get(SlackInstall, post.install_id) if post else None
        if approval is None or install is None or install.status != "active":
            return
        text = approval_text(db, approval)
        try:
            client(state, install).call("chat.update", json={
                "channel": post.channel_id, "ts": post.ts, "text": text, "blocks": approval_blocks(approval, text),
            })
        except SlackError as exc:
            if exc.token_dead:
                mark_broken(db, install, exc)
            else:
                log.warning("Slack notification for approval %s not updated: %s", approval_id, exc.code)


class SlackNotifier:
    """Runs tick() every few seconds in the background, while the server runs."""

    def __init__(self, state, every: float):
        self.state, self.every = state, every
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="agentdesk-slack-notify", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # keep the loop alive; the next tick tries again
                log.exception("Slack notifications failed")
            self._stop.wait(self.every)

    def tick(self) -> int:
        return tick(self.state)
