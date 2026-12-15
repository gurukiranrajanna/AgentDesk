"""AD-94: the daily spend cap is read and updated through the API."""
from app.models import UsageRecord


def test_defaults_come_from_the_environment(owner_client):
    r = owner_client.get("/api/settings")
    assert r.status_code == 200
    assert r.json() == {"daily_spend_cap_usd": 5.0, "timezone": "UTC", "spend_today_usd": 0.0}


def test_new_cap_is_saved_and_returned_on_the_next_read(owner_client):
    r = owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 12.5})
    assert r.status_code == 200 and r.json()["daily_spend_cap_usd"] == 12.5
    assert owner_client.get("/api/settings").json()["daily_spend_cap_usd"] == 12.5


def test_cap_can_be_removed_and_other_fields_are_left_alone(owner_client):
    owner_client.patch("/api/settings", json={"timezone": "Asia/Kolkata"})
    r = owner_client.patch("/api/settings", json={"daily_spend_cap_usd": None})
    assert r.json()["daily_spend_cap_usd"] is None
    assert r.json()["timezone"] == "Asia/Kolkata"
    # Sending only the time zone doesn't touch the cap.
    owner_client.patch("/api/settings", json={"daily_spend_cap_usd": 3})
    owner_client.patch("/api/settings", json={"timezone": "UTC"})
    assert owner_client.get("/api/settings").json()["daily_spend_cap_usd"] == 3.0


def test_bad_values_are_refused(owner_client):
    for body in ({"daily_spend_cap_usd": -1}, {"daily_spend_cap_usd": 1e9}, {"timezone": "Mars/Base"},
                 {"colour": "red"}):
        r = owner_client.patch("/api/settings", json=body)
        assert r.status_code == 422, body
        assert r.json()["error"]["code"] == "validation_error"


def test_spend_today_is_shown(owner_client, app):
    with app.state.db.SessionLocal() as s:
        s.add(UsageRecord(model="claude-opus-5-5", tokens_in=0, tokens_out=0, cost_micros=1_250_000))
        s.commit()
    assert owner_client.get("/api/settings").json()["spend_today_usd"] == 1.25


def test_settings_need_the_owner(client):
    assert client.get("/api/settings").status_code == 401
    assert client.patch("/api/settings", json={"daily_spend_cap_usd": 1}).status_code in (401, 403)
