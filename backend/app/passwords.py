"""Password hashing with scrypt from the standard library (no extra dependency)."""
import base64
import hashlib
import hmac
import secrets

_N, _R, _P, _DKLEN = 2**14, 8, 1, 32


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    return "scrypt${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt + digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, blob = stored.split("$")
        raw = base64.b64decode(blob)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    salt, digest = raw[:16], raw[16:]
    candidate = hashlib.scrypt(password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(digest))
    return hmac.compare_digest(candidate, digest)
