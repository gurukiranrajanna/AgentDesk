from app.ratelimit import LoginLimiter
from tests.conftest import OWNER


def test_repeated_failures_lock_further_attempts(owner_client):
    owner_client.cookies.clear()
    for _ in range(5):
        assert owner_client.post("/api/auth/login", json={**OWNER, "password": "wrong"}).status_code == 401
    r = owner_client.post("/api/auth/login", json=OWNER)  # even the right password is refused now
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "too_many_attempts"
    assert int(r.headers["retry-after"]) > 0


def test_cooldown_ends():
    now = [0.0]
    limiter = LoginLimiter(max_failures=3, cooldown_seconds=60, clock=lambda: now[0])
    for _ in range(3):
        limiter.record_failure("ip")
    assert limiter.retry_after("ip") > 0
    now[0] = 61
    assert limiter.retry_after("ip") == 0


def test_failures_outside_the_window_do_not_count():
    now = [0.0]
    limiter = LoginLimiter(max_failures=3, window_seconds=10, clock=lambda: now[0])
    limiter.record_failure("ip")
    limiter.record_failure("ip")
    now[0] = 20
    limiter.record_failure("ip")
    assert limiter.retry_after("ip") == 0


def test_success_resets_the_count():
    limiter = LoginLimiter(max_failures=2)
    limiter.record_failure("ip")
    limiter.record_success("ip")
    limiter.record_failure("ip")
    assert limiter.retry_after("ip") == 0
