"""Check that a request really comes from Slack (AD-58).

Slack signs every event and button press with the app's signing secret: v0=HMAC-SHA256 of
"v0:{timestamp}:{raw body}". A request older than five minutes is refused, so a recorded one can't be replayed.
"""
import hashlib
import hmac
import time

MAX_AGE_SECONDS = 300


def is_from_slack(signing_secret: str, timestamp: str, body: bytes, signature: str, now: float | None = None) -> bool:
    if not (signing_secret and timestamp and signature):
        return False
    try:
        sent = int(timestamp)
    except ValueError:
        return False
    if abs((now or time.time()) - sent) > MAX_AGE_SECONDS:
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def sign(signing_secret: str, timestamp: str, body: bytes) -> str:
    """What Slack would send. Used by tests."""
    base = b"v0:" + timestamp.encode() + b":" + body
    return "v0=" + hmac.new(signing_secret.encode(), base, hashlib.sha256).hexdigest()
