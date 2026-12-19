"""Check that a request really comes from Discord (AD-156).

Discord signs every call to the interactions endpoint with the application's Ed25519 key: the signature
covers the timestamp header followed by the raw body, and the application's public key checks it. Discord
itself tests the endpoint with a bad signature and expects 401. A request older than five minutes is
refused too, so a recorded one can't be replayed.
"""
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

MAX_AGE_SECONDS = 300


def is_from_discord(public_key_hex: str, timestamp: str, body: bytes, signature_hex: str,
                    now: float | None = None) -> bool:
    if not (public_key_hex and timestamp and signature_hex):
        return False
    try:
        sent = int(timestamp)
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex.strip()))
        signature = bytes.fromhex(signature_hex)
    except ValueError:
        return False
    if abs((now or time.time()) - sent) > MAX_AGE_SECONDS:
        return False
    try:
        key.verify(signature, timestamp.encode() + body)
    except InvalidSignature:
        return False
    return True


def sign(private_key: Ed25519PrivateKey, timestamp: str, body: bytes) -> str:
    """What Discord would send. Used by tests."""
    return private_key.sign(timestamp.encode() + body).hex()
