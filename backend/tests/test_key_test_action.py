import httpx2
import pytest

from app.runners import RunnerError
from app.runners.claude import ClaudeRunner
from tests.fake_claude import error_response, fake_client

KEY = "sk-ant-api03-testkey-abcd"


@pytest.fixture
def key_id(owner_client):
    return owner_client.post("/api/keys", json={"api_key": KEY}).json()["id"]


def test_good_key(owner_client, key_id):
    r = owner_client.post(f"/api/keys/{key_id}/test")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "model": "stub", "error": None}


def test_bad_key_shows_a_clear_error(owner_client, key_id, stub):
    stub.check_error = RunnerError("bad_key", "The provider rejected the API key. Check it or add a new one.")
    body = owner_client.post(f"/api/keys/{key_id}/test").json()
    assert body["ok"] is False
    assert body["error"]["code"] == "bad_key"
    assert "rejected" in body["error"]["message"]
    assert KEY not in str(body)


def test_runner_gets_the_decrypted_key(owner_client, key_id, app, stub):
    seen = []
    app.state.runner_factory = lambda api_key, target=None: seen.append(api_key) or stub
    owner_client.post(f"/api/keys/{key_id}/test")
    assert seen == [KEY]


def test_unknown_key_is_404(owner_client):
    assert owner_client.post("/api/keys/999/test").status_code == 404


def test_needs_sign_in_and_csrf(owner_client, key_id):
    del owner_client.headers["X-CSRF-Token"]
    assert owner_client.post(f"/api/keys/{key_id}/test").status_code == 403


def test_claude_check_uses_a_free_model_lookup():
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.method, request.url.path))
        return httpx2.Response(200, json={"type": "model", "id": "claude-opus-5-5", "display_name": "Claude Opus 5.5",
                                          "created_at": "2026-01-01T00:00:00Z"})

    assert ClaudeRunner("x", client=fake_client(handler)).check() == "claude-opus-5-5"
    assert seen == [("GET", "/v1/models/claude-opus-5-5")]


def test_claude_check_bad_key():
    runner = ClaudeRunner("x", client=fake_client(lambda r: error_response(401, "authentication_error")), max_retries=0)
    with pytest.raises(RunnerError) as exc:
        runner.check()
    assert exc.value.code == "bad_key"
