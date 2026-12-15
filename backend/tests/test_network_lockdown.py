import inspect

import pytest
from fastapi.testclient import TestClient

import app.__main__ as entry
from app.main import create_app
from app.security_net import is_local_origin


def test_server_binds_to_loopback_only():
    assert entry.HOST == "127.0.0.1"
    source = inspect.getsource(entry.main)
    assert "host=HOST" in source


def test_cors_allows_the_local_frontend(client):
    r = client.options(
        "/openapi.json",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_refuses_other_origins(client):
    r = client.get("/openapi.json", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_non_local_host_header_is_rejected(app):
    with TestClient(app, base_url="http://agentdesk.example.com") as c:
        assert c.get("/openapi.json").status_code == 400


def test_non_local_cors_origin_cannot_be_configured(settings):
    bad = settings.model_copy(update={"cors_origins": ["https://myapp.example.com"]})
    with pytest.raises(ValueError, match="localhost"):
        create_app(bad)


@pytest.mark.parametrize(
    "origin,ok",
    [("http://localhost:5173", True), ("http://127.0.0.1:3000", True), ("http://192.168.1.5:5173", False), ("null", False)],
)
def test_is_local_origin(origin, ok):
    assert is_local_origin(origin) is ok
