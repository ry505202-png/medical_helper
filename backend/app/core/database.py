"""SQLAlchemy 2.0 engine, session management, and parameterized health check."""

import sqlite3
from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """Declarative base class for all MediSync ORM models."""


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for the given database URL.

    Args:
        database_url: SQLAlchemy connection URI.

    Returns:
        Configured SQLAlchemy Engine instance.
    """
    connect_args: dict[str, Any] = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )

    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: object, _connection_record: object) -> None:
            if isinstance(dbapi_connection, sqlite3.Connection):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a SQLAlchemy sessionmaker bound to the provided engine.

    Args:
        engine: SQLAlchemy Engine instance.

    Returns:
        Configured sessionmaker yielding Session instances.
    """
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create database tables registered on Base metadata if they do not exist.

    Args:
        engine: SQLAlchemy Engine instance.
    """
    import app.models  # noqa: F401  # Register all ORM models before create_all.

    Base.metadata.create_all(bind=engine)


def check_db_connection(session: Session) -> bool:
    """Verify database connectivity using a parameterized static probe query.

    Args:
        session: Active SQLAlchemy Session.

    Returns:
        True if the database responds to SELECT 1, otherwise False.
    """
    try:
        result = session.execute(text("SELECT :probe"), {"probe": 1}).scalar()
        return result == 1
    except Exception:
        return False


def iter_db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a database session and ensure it closes after request completion.

    Args:
        session_factory: SQLAlchemy sessionmaker callable.

    Yields:
        Active SQLAlchemy Session.
    """
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
