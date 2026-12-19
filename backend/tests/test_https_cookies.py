"""AD-66: on a host with an https address, the session cookies are Secure and browsers are told to stay on https."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

OWNER = {"email": "owner@example.com", "password": "correct horse battery"}


def set_cookies(response) -> dict[str, str]:
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


@pytest.fixture
def hosted(settings):
    app = create_app(settings.model_copy(update={"public_url": "https://desk.example.com"}))
    with TestClient(app, base_url="https://desk.example.com") as c:
        yield c


def test_on_an_https_host_both_cookies_are_secure(hosted):
    r = hosted.post("/api/auth/setup", json=OWNER)
    assert r.status_code == 201, r.text
    cookies = set_cookies(r)
    assert "secure" in cookies["agentdesk_session"].lower() and "secure" in cookies["agentdesk_csrf"].lower()
    assert "httponly" in cookies["agentdesk_session"].lower() and "httponly" not in cookies["agentdesk_csrf"].lower()


def test_on_an_https_host_browsers_are_told_to_keep_to_https(hosted):
    assert hosted.get("/api/health").headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"


def test_on_a_laptop_cookies_work_over_plain_http(client):
    r = client.post("/api/auth/setup", json=OWNER)
    assert "secure" not in set_cookies(r)["agentdesk_session"].lower()
    assert "strict-transport-security" not in client.get("/api/health").headers


def test_the_same_server_reached_at_localhost_keeps_plain_cookies(settings):
    """A laptop with an https tunnel for Slack is still signed into at http://localhost."""
    app = create_app(settings.model_copy(update={"public_url": "https://desk.example.com"}))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        r = c.post("/api/auth/setup", json=OWNER)
        assert "secure" not in set_cookies(r)["agentdesk_session"].lower()
        assert "strict-transport-security" not in c.get("/api/health").headers
        assert c.get("/api/auth/me").status_code == 200
