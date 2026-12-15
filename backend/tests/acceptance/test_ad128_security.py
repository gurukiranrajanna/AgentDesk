"""AD-128 acceptance: each security control has a test that fails when the control is removed.

scripts/check_security_tests.py proves that by switching each control off and running its tests. This module
adds what that check found missing: the header tests compared against the app's own HEADERS table, so a
header dropped from the table went unnoticed. Here the expected values are written out.
"""
import pytest

EXPECTED = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
}


@pytest.mark.parametrize("path", ["/api/health", "/api/projects", "/api/nope"])
def test_every_response_carries_the_security_headers(client, path):
    r = client.get(path)
    for name, value in EXPECTED.items():
        assert r.headers.get(name) == value, name
    assert "frame-ancestors 'none'" in r.headers.get("Content-Security-Policy", "")


def test_signed_out_requests_are_refused(client):
    assert client.get("/api/projects").status_code == 401
    assert client.post("/api/projects", json={"name": "x"}).status_code == 401


def test_csrf_header_is_required_once_signed_in(owner_client):
    token = owner_client.headers.pop("X-CSRF-Token")
    try:
        r = owner_client.post("/api/projects", json={"name": "x"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    finally:
        owner_client.headers["X-CSRF-Token"] = token
    assert owner_client.post("/api/projects", json={"name": "x"}).status_code == 201


def test_api_key_is_never_returned(owner_client):
    secret = "sk-ant-api03-acceptance-secret-7c1d"
    created = owner_client.post("/api/keys", json={"api_key": secret}).json()
    listed = owner_client.get("/api/keys").text
    assert secret not in str(created) and secret not in listed
    assert created["last4"] == "7c1d"
