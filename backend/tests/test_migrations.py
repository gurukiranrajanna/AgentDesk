from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from app.db import Base
from app.migrations import alembic_config, upgrade_to_head


def test_fresh_database_builds_from_migrations_alone(tmp_path):
    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    upgrade_to_head(url)
    tables = set(inspect(create_engine(url)).get_table_names())
    assert "alembic_version" in tables
    # Every table the models define exists after migrations, with nothing missing.
    assert set(Base.metadata.tables) <= tables


def test_migrations_form_a_single_line():
    script = ScriptDirectory.from_config(alembic_config("sqlite://"))
    assert len(script.get_heads()) == 1


def test_models_match_migrations(db_url):
    """Fails if a model changes without a matching migration."""
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext

    from app.db import make_engine

    with make_engine(db_url).connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": True})
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == []
