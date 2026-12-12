"""Encrypt the bring-your-own LLM key at rest (AD-15).

Fernet (AES-128-CBC + HMAC-SHA256) with the master key from
AGENTDESK_MASTER_KEY. The plain key is only ever held in memory while a
provider call is made; it never goes into the database, logs or prompts.
"""
from cryptography.fernet import Fernet, InvalidToken


class KeyCipher:
    def __init__(self, master_key: str):
        try:
            self._fernet = Fernet(master_key.encode())
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "AGENTDESK_MASTER_KEY must be 32 random bytes in url-safe base64 (see backend/.env.example)."
            ) from exc

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("The stored key cannot be decrypted with the current master key.") from exc


def last4(plain: str) -> str:
    return plain[-4:]


def mask(plain_or_last4: str) -> str:
    return "••••" + plain_or_last4[-4:]
