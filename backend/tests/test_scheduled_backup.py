"""AD-148: on a hosted server the host's scheduled job takes the backup through a protected endpoint."""
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.backup import list_backups
from app.config import MissingSecretError
from app.main import create_app
from tests.conftest import TEST_POSTGRES_URL

SECRET = "cron-" + "x" * 32  # a test value, long enough for the 32-character rule


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "backups"


@pytest.fixture
def settings(settings, folder):
    return settings.model_copy(update={"backup_cron_secret": SecretStr(SECRET), "backup_dir": str(folder)})


def scheduled(client, token: str | None = SECRET):
    headers = {"authorization": f"Bearer {token}"} if token is not None else {}
    return client.post("/api/backups/scheduled", headers=headers)


@pytest.mark.skipif(bool(TEST_POSTGRES_URL), reason="SQLite file backups only; Postgres dumps come with AD-149")
def test_the_scheduled_job_takes_the_days_backup_without_a_session(client, folder):
    r = scheduled(client)
    assert r.status_code == 201, r.text
    assert [b.name for b in list_backups(folder)] == [r.json()["name"]]


def test_a_wrong_or_missing_secret_is_refused(client, folder):
    assert scheduled(client, "not-the-secret").status_code == 401
    assert scheduled(client, None).status_code == 401
    assert client.post("/api/backups/scheduled", headers={"authorization": SECRET}).status_code == 401  # no Bearer
    assert list_backups(folder) == []


def test_a_signed_in_owner_still_needs_the_secret(owner_client):
    assert owner_client.post("/api/backups/scheduled").status_code == 401


def test_without_a_secret_the_endpoint_is_off(settings, folder):
    app = create_app(settings.model_copy(update={"backup_cron_secret": None}))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        assert scheduled(c).status_code == 404


def test_with_a_secret_the_in_process_nightly_job_does_not_run(settings, folder):
    app = create_app(settings.model_copy(update={"backup_enabled": True, "backup_hour": 0}))
    with TestClient(app, base_url="http://127.0.0.1:8000"):
        time.sleep(1)
    assert list_backups(folder) == []


def test_a_short_secret_stops_the_server_starting(settings):
    with pytest.raises(MissingSecretError, match="at least 32 characters"):
        create_app(settings.model_copy(update={"backup_cron_secret": SecretStr("too-short")}))
