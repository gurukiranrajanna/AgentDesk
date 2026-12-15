def test_state_changing_request_without_token_is_rejected(owner_client):
    owner_client.headers.pop("X-CSRF-Token")
    r = owner_client.post("/api/auth/logout")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"


def test_wrong_token_is_rejected(owner_client):
    owner_client.headers["X-CSRF-Token"] = "forged"
    assert owner_client.post("/api/auth/logout").status_code == 403


def test_matching_token_is_accepted(owner_client):
    assert owner_client.post("/api/auth/logout").status_code == 204


def test_safe_methods_need_no_token(owner_client):
    owner_client.headers.pop("X-CSRF-Token")
    assert owner_client.get("/api/auth/me").status_code == 200


def test_csrf_cookie_is_readable_by_the_web_app(client):
    from tests.conftest import OWNER

    r = client.post("/api/auth/setup", json=OWNER)
    csrf_cookie = next(c for c in r.headers.get_list("set-cookie") if c.startswith("agentdesk_csrf="))
    assert "httponly" not in csrf_cookie.lower()
