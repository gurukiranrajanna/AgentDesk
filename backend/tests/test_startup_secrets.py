import pytest

from app.config import MissingSecretError, Settings
from app.main import create_app


def test_start_without_master_key_fails_with_a_clear_message(db_url):
    settings = Settings(database_url=db_url, master_key=None, session_secret="s")
    with pytest.raises(MissingSecretError, match="AGENTDESK_MASTER_KEY"):
        create_app(settings)


def test_start_without_session_secret_fails(db_url):
    settings = Settings(database_url=db_url, master_key="m", session_secret="  ")
    with pytest.raises(MissingSecretError, match="AGENTDESK_SESSION_SECRET"):
        create_app(settings)


def test_secrets_never_print(settings):
    text = repr(settings) + str(settings.model_dump())
    assert settings.master_key.get_secret_value() not in text
    assert settings.session_secret.get_secret_value() not in text


def test_secrets_are_read_from_environment(monkeypatch, db_url):
    from tests.conftest import TEST_MASTER_KEY

    monkeypatch.setenv("AGENTDESK_MASTER_KEY", TEST_MASTER_KEY)
    monkeypatch.setenv("AGENTDESK_SESSION_SECRET", "also-env")
    s = Settings(database_url=db_url, _env_file=None)
    assert s.master_key.get_secret_value() == TEST_MASTER_KEY
    create_app(s)


def test_app_starts_with_both_secrets(app):
    assert app.title == "AgentDesk"
