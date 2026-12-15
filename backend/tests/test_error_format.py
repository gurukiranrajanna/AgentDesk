from fastapi.testclient import TestClient

from app.errors import ApiError


def _shape_ok(body):
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert isinstance(body["error"]["message"], str)


def test_unknown_route_uses_the_standard_shape(client):
    r = client.get("/api/nope")
    assert r.status_code == 404
    _shape_ok(r.json())
    assert r.json()["error"]["code"] == "not_found"


def test_api_error_uses_the_standard_shape(app):
    @app.get("/boom-api")
    def boom_api():
        raise ApiError(409, "conflict", "Handle @ceo is taken.")

    with TestClient(app, base_url="http://127.0.0.1") as c:
        r = c.get("/boom-api")
    assert r.status_code == 409
    _shape_ok(r.json())
    assert r.json()["error"]["message"] == "Handle @ceo is taken."


def test_server_error_has_same_shape_and_no_stack_trace(app):
    @app.get("/boom")
    def boom():
        raise RuntimeError("secret sk-ant-123 in a traceback")

    with TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        r = c.get("/boom")
    assert r.status_code == 500
    _shape_ok(r.json())
    assert "Traceback" not in r.text and "sk-ant" not in r.text


def test_bad_request_and_server_error_share_the_format(app):
    @app.get("/typed/{n}")
    def typed(n: int):
        raise RuntimeError("x")

    with TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        bad = c.get("/typed/abc")
        err = c.get("/typed/1")
    assert bad.status_code == 422 and err.status_code == 500
    assert set(bad.json()["error"]) == set(err.json()["error"])
