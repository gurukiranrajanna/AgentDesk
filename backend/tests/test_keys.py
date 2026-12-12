import logging

import pytest
from sqlalchemy import select

from app.crypto import KeyCipher
from app.models import LlmKey
from tests.conftest import TEST_MASTER_KEY

PLAIN = "sk-ant-api03-SECRETSECRETSECRET-wxyz"


def test_cipher_round_trip_and_wrong_master_key():
    c = KeyCipher(TEST_MASTER_KEY)
    token = c.encrypt(PLAIN)
    assert PLAIN not in token and c.decrypt(token) == PLAIN
    from cryptography.fernet import Fernet

    with pytest.raises(ValueError):
        KeyCipher(Fernet.generate_key().decode()).decrypt(token)


def test_bad_master_key_stops_startup(settings):
    from pydantic import SecretStr

    from app.main import create_app

    with pytest.raises(ValueError, match="AGENTDESK_MASTER_KEY"):
        create_app(settings.model_copy(update={"master_key": SecretStr("too-short")}))


def test_key_is_encrypted_at_rest_and_only_last4_is_returned(owner_client, app, caplog):
    caplog.set_level(logging.DEBUG)
    r = owner_client.post("/api/keys", json={"api_key": PLAIN})
    assert r.status_code == 201
    body = r.json()
    assert body["last4"] == "wxyz" and body["is_default"] is True
    assert PLAIN not in r.text
    assert PLAIN not in owner_client.get("/api/keys").text
    with app.state.db.SessionLocal() as s:
        row = s.scalars(select(LlmKey)).one()
        assert PLAIN not in row.encrypted_key
        assert app.state.cipher.decrypt(row.encrypted_key) == PLAIN
    assert PLAIN not in caplog.text


def test_new_default_replaces_old_default(owner_client):
    a = owner_client.post("/api/keys", json={"api_key": "sk-ant-first-aaaa"}).json()
    b = owner_client.post("/api/keys", json={"api_key": "sk-ant-second-bbbb", "is_default": False}).json()
    assert not b["is_default"]
    owner_client.post(f"/api/keys/{b['id']}/default")
    keys = {k["id"]: k["is_default"] for k in owner_client.get("/api/keys").json()}
    assert keys == {a["id"]: False, b["id"]: True}


def test_project_can_point_at_its_own_key_and_back(owner_client):
    k = owner_client.post("/api/keys", json={"api_key": "sk-ant-first-aaaa"}).json()
    pid = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    assert owner_client.patch(f"/api/projects/{pid}", json={"llm_key_id": k["id"]}).json()["llm_key_id"] == k["id"]
    assert owner_client.patch(f"/api/projects/{pid}", json={"llm_key_id": None}).json()["llm_key_id"] is None
    assert owner_client.patch(f"/api/projects/{pid}", json={"llm_key_id": 999}).status_code == 404


def test_validation_error_does_not_echo_the_key(owner_client):
    r = owner_client.post("/api/keys", json={"api_key": PLAIN, "provider": "nope"})
    assert r.status_code == 422
    assert PLAIN not in r.text


def test_keys_need_sign_in(client):
    assert client.get("/api/keys").status_code == 401
