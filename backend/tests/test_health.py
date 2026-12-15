from sqlalchemy.exc import OperationalError


def test_health_ok_when_database_reachable(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_health_error_when_database_unreachable(app, client, monkeypatch):
    def broken_connect():
        raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(app.state.db.engine, "connect", broken_connect)
    r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "database_unavailable"
