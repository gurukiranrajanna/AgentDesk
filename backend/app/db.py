"""Database engine, session and declarative base (SQLAlchemy 2)."""
from collections.abc import Iterator

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Stable constraint names so Alembic migrations stay portable to Postgres (AD-40).
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# AD-66: how long a SQLite write waits for another to finish before giving up (seconds).
SQLITE_LOCK_WAIT = 30


def make_engine(url: str, pool_size: int | None = None, max_overflow: int | None = None) -> Engine:
    sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False, "timeout": SQLITE_LOCK_WAIT} if sqlite else {}
    pool = {k: v for k, v in (("pool_size", pool_size), ("max_overflow", max_overflow)) if v is not None}
    in_memory = sqlite and (url in ("sqlite://", "sqlite:///:memory:") or "mode=memory" in url)
    engine = create_engine(url, connect_args=connect_args, **({} if in_memory else pool))
    if sqlite:

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")  # needed for ON DELETE CASCADE
            # AD-66: readers don't wait for a writer, and a writer doesn't wait for readers.
            if not in_memory:
                cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


class Database:
    """Holds the engine and session factory for one app instance."""

    def __init__(self, url: str, pool_size: int | None = None, max_overflow: int | None = None):
        self.url = url
        self.engine = make_engine(url, pool_size, max_overflow)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

    def session(self) -> Iterator[Session]:
        db = self.SessionLocal()
        try:
            yield db
        finally:
            db.close()
