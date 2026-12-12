"""Shared setup for flow tests: allowlisted host, shared secret and a fake n8n."""
import json

import httpx
from pydantic import SecretStr

HOST = "n8n.example.com"
SECRET = "flow-secret-for-tests-0123456789"


def flow_settings(settings):
    return settings.model_copy(
        update={"flow_allowed_hosts": [HOST], "flow_secret": SecretStr(SECRET), "flow_timeout_seconds": 2.0}
    )


class FakeN8n:
    """Records calls; answers like an n8n webhook that checks the secret header."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.reply: httpx.Response | Exception = httpx.Response(200, json={"text": "ok"})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.headers.get("X-AgentDesk-Flow-Secret") != SECRET:
            return httpx.Response(403, json={"message": "forbidden"})
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def payload(self, i=-1) -> dict:
        return json.loads(self.calls[i].content)

    @property
    def transport(self):
        return httpx.MockTransport(self)


def add_flow(app, project_id, name, url=f"https://{HOST}/webhook/x", **extra):
    from app.models import Flow

    with app.state.db.SessionLocal() as db:
        flow = Flow(project_id=project_id, name=name, webhook_url=url, **extra)
        db.add(flow)
        db.commit()
        return flow.id
