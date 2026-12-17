from app import sessions
from app.passwords import hash_password, verify_password
from tests.conftest import OWNER


def test_password_hash_round_trip():
    h = hash_password("hunter22222")
    assert "hunter" not in h
    assert verify_password("hunter22222", h)
    assert not verify_password("wrong", h)


def test_status_reports_setup_needed_before_owner_exists(client):
    assert client.get("/api/auth/status").json() == {"setup_needed": True, "signed_in": False, "signup": "invite"}


def test_setup_creates_owner_and_signs_in(client):
    r = client.post("/api/auth/setup", json=OWNER)
    assert r.status_code == 201
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/api/auth/me").json()["email"] == OWNER["email"]


def test_only_one_owner_can_be_created(owner_client):
    r = owner_client.post("/api/auth/setup", json={"email": "two@example.com", "password": "another password"})
    assert r.status_code == 409


def test_protected_route_rejects_request_without_session(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "not_signed_in"


def test_tampered_cookie_is_rejected(owner_client):
    token = owner_client.cookies.get(sessions.COOKIE_NAME)
    # Replace the cookie at the same domain, so only the tampered value is sent.
    owner_client.cookies.set(sessions.COOKIE_NAME, token[:-2] + "xx", domain="127.0.0.1")
    assert owner_client.get("/api/auth/me").status_code == 401


def test_login_and_logout(owner_client):
    owner_client.post("/api/auth/logout")
    owner_client.cookies.clear()
    assert owner_client.get("/api/auth/me").status_code == 401
    bad = owner_client.post("/api/auth/login", json={**OWNER, "password": "nope"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "bad_credentials"
    ok = owner_client.post("/api/auth/login", json=OWNER)
    assert ok.status_code == 200
    owner_client.headers["X-CSRF-Token"] = owner_client.cookies.get("agentdesk_csrf")
    assert owner_client.get("/api/auth/me").status_code == 200


def test_expired_session_is_rejected():
    data = sessions.new_session(1)
    token = sessions.encode("s", data)
    assert sessions.decode("s", token) == data
    assert sessions.decode("s", token, now=data.issued_at + sessions.MAX_AGE_SECONDS + 1) is None
