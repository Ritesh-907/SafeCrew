"""SQLAlchemy engine and session helpers for PostgreSQL (prod) and SQLite (local/tests)."""

from __future__ import annotations

from pathlib import Path
from typing import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Declarative base for all SafeCrew database models."""


def create_engine_from_url(database_url: str) -> Engine:
    """Create a SQLAlchemy engine tuned for either SQLite or PostgreSQL."""
    if database_url.startswith("sqlite"):
        if database_url.startswith("sqlite:///") and not database_url.endswith(":memory:"):
            db_path = Path(database_url.replace("sqlite:///", "", 1))
            db_path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    # PostgreSQL (e.g. Neon): enable pool_pre_ping to recover cleanly after idle sleep.
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=300,
        future=True,
    )


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured SQLAlchemy session factory."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create all missing database tables."""
    # Ensure models are imported before metadata creation.
    from backend import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db_from_factory(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a DB session per request and guarantee cleanup."""
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
