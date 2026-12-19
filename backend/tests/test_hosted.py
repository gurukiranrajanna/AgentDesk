"""AD-147: running the backend on a container host (Render), behind the Vercel frontend."""
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

import app.hosted as hosted
from app.config import MissingSecretError, Settings, check_required_secrets, served_over_https
from app.main import create_app
from tests.conftest import OWNER

PROXY = "proxy-secret-for-tests-0123456789abcdef"
FRONTEND = "https://agentdesk.vercel.app"
RENDER_HOST = "agentdesk-api.onrender.com"


def hosted_settings(settings, **over):
    return settings.model_copy(update={
        "hosted": True, "public_url": FRONTEND, "proxy_secret": SecretStr(PROXY),
        "render_external_hostname": RENDER_HOST, **over,
    })


@pytest.fixture
def api(settings):
    """The hosted app reached the way Vercel's proxy reaches it: at the Render address, with the secret."""
    with TestClient(create_app(hosted_settings(settings)), base_url=f"https://{RENDER_HOST}") as c:
        c.headers["x-agentdesk-proxy"] = PROXY
        yield c


def test_the_hosted_server_refuses_to_start_without_its_settings(settings, monkeypatch):
    settings = settings.model_copy(update={"database_url": "sqlite:///./agentdesk.db"})  # a laptop's settings
    assert len(hosted.problems(settings)) == 4  # not hosted, no https address, no proxy secret, not Postgres
    monkeypatch.setattr(hosted, "get_settings", lambda: settings)
    monkeypatch.setattr(hosted.uvicorn, "run", lambda *a, **k: pytest.fail("started anyway"))
    with pytest.raises(SystemExit) as stopped:
        hosted.main()
    assert "AGENTDESK_PROXY_SECRET" in str(stopped.value) and "Postgres" in str(stopped.value)


def test_a_complete_hosted_setup_starts_on_all_addresses(settings, monkeypatch):
    ready = hosted_settings(settings, database_url="postgresql+psycopg://u:p@db.internal/agentdesk")
    assert hosted.problems(ready) == []
    started = {}
    monkeypatch.setattr(hosted, "get_settings", lambda: ready)
    monkeypatch.setattr(hosted.uvicorn, "run", lambda *a, **k: started.update(k))
    monkeypatch.setenv("PORT", "10123")
    hosted.main()
    assert started["host"] == "0.0.0.0" and started["port"] == 10123 and started["workers"] == 1


def test_host_database_addresses_use_the_psycopg_driver():
    for given in ("postgres://u:p@h:5432/db", "postgresql://u:p@h:5432/db"):
        assert Settings(database_url=given).database_url == "postgresql+psycopg://u:p@h:5432/db"
    assert Settings(database_url="sqlite:///./x.db").database_url == "sqlite:///./x.db"


def test_every_hosted_request_counts_as_https(settings):
    assert served_over_https(hosted_settings(settings), RENDER_HOST) is True
    assert served_over_https(settings, "127.0.0.1") is False


def test_a_short_proxy_secret_stops_startup(settings):
    with pytest.raises(MissingSecretError, match="AGENTDESK_PROXY_SECRET"):
        check_required_secrets(settings.model_copy(update={"proxy_secret": SecretStr("short")}))


def test_requests_that_skip_the_proxy_are_refused(api):
    assert api.get("/api/auth/status").status_code == 200
    r = api.get("/api/auth/status", headers={"x-agentdesk-proxy": "guess"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "not_via_proxy"
    del api.headers["x-agentdesk-proxy"]
    assert api.get("/api/auth/status").status_code == 403


def test_the_hosts_health_check_needs_no_secret(api):
    del api.headers["x-agentdesk-proxy"]
    assert api.get("/api/health").status_code == 200


def test_only_the_hosted_addresses_are_accepted(settings):
    app = create_app(hosted_settings(settings))
    with TestClient(app, base_url="https://agentdesk.vercel.app", headers={"x-agentdesk-proxy": PROXY}) as c:
        assert c.get("/api/health").status_code == 200
    with TestClient(app, base_url="https://evil.example.com", headers={"x-agentdesk-proxy": PROXY}) as c:
        assert c.get("/api/health").status_code == 400


def test_cookies_are_secure_when_hosted(api):
    r = api.post("/api/auth/setup", json=OWNER)
    assert r.status_code == 201
    assert all("Secure" in c for c in r.headers.get_list("set-cookie"))


def test_sign_in_limits_count_each_visitor_not_the_proxy(api):
    api.post("/api/auth/setup", json=OWNER)
    api.cookies.clear()
    for _ in range(5):
        r = api.post("/api/auth/login", json={**OWNER, "password": "wrong"}, headers={"x-real-ip": "203.0.113.7"})
        assert r.status_code == 401
    assert api.post("/api/auth/login", json=OWNER, headers={"x-real-ip": "203.0.113.7"}).status_code == 429
    assert api.post("/api/auth/login", json=OWNER, headers={"x-real-ip": "198.51.100.2"}).status_code == 200
