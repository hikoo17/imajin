"""SQLAlchemy database lifecycle and request-scoped sessions."""

from __future__ import annotations

import logging
from collections.abc import Generator

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


logger = logging.getLogger(__name__)
_engine: Engine | None = None
SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False, class_=Session)


def configure_database(database_url: str) -> Engine:
    global _engine
    if _engine is not None and str(_engine.url) == database_url:
        return _engine
    if _engine is not None:
        _engine.dispose()

    options: dict = {"pool_pre_ping": True}
    if database_url.startswith("sqlite+pysqlite:///:memory:"):
        options.update(
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    _engine = create_engine(database_url, **options)
    SessionLocal.configure(bind=_engine)
    return _engine


def create_schema() -> None:
    if _engine is None:
        raise RuntimeError("Database has not been configured")
    # Import models before create_all so their metadata is registered.
    from models import auth as _auth_models  # noqa: F401
    from models import monitoring as _monitoring_models  # noqa: F401
    from models import security as _security_models  # noqa: F401

    Base.metadata.create_all(bind=_engine)
    _add_auth_session_metadata_columns()


def _add_auth_session_metadata_columns() -> None:
    """Apply the small additive migration needed by existing installations."""
    if _engine is None:
        raise RuntimeError("Database has not been configured")

    existing = {column["name"] for column in inspect(_engine).get_columns("auth_sessions")}
    additions = {
        "last_seen_at": "DATETIME NULL",
        "ip_address": "VARCHAR(45) NULL",
        "user_agent": "VARCHAR(512) NULL",
    }
    missing = [(name, definition) for name, definition in additions.items() if name not in existing]
    if not missing:
        return

    with _engine.begin() as connection:
        for name, definition in missing:
            connection.execute(
                text(f"ALTER TABLE auth_sessions ADD COLUMN {name} {definition}")
            )
            logger.info("Added auth_sessions.%s", name)


def get_db() -> Generator[Session, None, None]:
    if _engine is None:
        raise RuntimeError("Database has not been configured")
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
