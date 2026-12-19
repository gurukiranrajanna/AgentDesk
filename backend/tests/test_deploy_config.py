"""AD-146, AD-147: the Vercel and Render setup files agree with each other and with the backend."""
import json
from pathlib import Path

import yaml

from app.config import Settings
from app.headers import CSP
from app.security_net import PROXY_HEADER

ROOT = Path(__file__).resolve().parents[2]
VERCEL = json.loads((ROOT / "frontend" / "vercel.json").read_text())
RENDER = yaml.safe_load((ROOT / "render.yaml").read_text())


def _api_route() -> dict:
    [route] = [r for r in VERCEL["routes"] if r["src"] == "/api/(.*)"]
    return route


def test_vercel_forwards_api_calls_to_the_backend_with_the_proxy_secret():
    route = _api_route()
    assert route["dest"] == "${AGENTDESK_API_URL}/api/$1" and route["env"] == ["AGENTDESK_API_URL"]
    [transform] = route["transforms"]
    assert transform["type"] == "request.headers" and transform["op"] == "set"
    assert transform["target"]["key"] == PROXY_HEADER
    assert transform["args"] == "$AGENTDESK_PROXY_SECRET" and transform["env"] == ["AGENTDESK_PROXY_SECRET"]


def test_pages_get_the_same_security_headers_as_the_backend():
    headers = {h["key"]: h["value"] for rule in VERCEL["headers"] for h in rule["headers"]}
    assert headers["Content-Security-Policy"] == CSP
    assert headers["X-Frame-Options"] == "DENY" and "max-age=" in headers["Strict-Transport-Security"]


def test_every_page_path_except_the_api_falls_back_to_the_app():
    assert VERCEL["rewrites"] == [{"source": "/((?!api/).*)", "destination": "/index.html"}]


def test_render_sets_only_settings_the_backend_knows():
    [web] = RENDER["services"]
    keys = {v["key"] for v in web["envVars"]}
    known = {f"AGENTDESK_{name.upper()}" for name in Settings.model_fields}
    assert keys <= known, keys - known
    assert {"AGENTDESK_DATABASE_URL", "AGENTDESK_MASTER_KEY", "AGENTDESK_SESSION_SECRET",
            "AGENTDESK_PROXY_SECRET", "AGENTDESK_PUBLIC_URL"} <= keys


def test_render_deploys_main_after_ci_and_checks_health():
    [web] = RENDER["services"]
    assert web["branch"] == "main" and web["autoDeployTrigger"] == "checksPass"
    assert web["healthCheckPath"] == "/api/health" and web["preDeployCommand"] == "alembic upgrade head"
    [db] = RENDER["databases"]
    assert db["ipAllowList"] == [] and db["postgresMajorVersion"] == "18"


def test_api_answers_are_never_cached(client):
    assert client.get("/api/health").headers["cache-control"] == "no-store"
