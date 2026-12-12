import pytest

from app.migrations import upgrade_to_head


@pytest.fixture
def db_url(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    upgrade_to_head(url)
    return url


@pytest.fixture
def session(db_url):
    from app.db import Database

    db = Database(db_url)
    with db.SessionLocal() as s:
        yield s
