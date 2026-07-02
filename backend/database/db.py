"""Database engine and session management.

A thin wrapper around a SQLAlchemy engine + session factory. Defaults to a local
SQLite file so the platform works with zero infrastructure; set
``ITB_DATABASE_URL`` or pass ``url=`` (e.g. ``postgresql+psycopg://...``) for
PostgreSQL.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.core.logging_setup import get_logger
from backend.database.models import Base

log = get_logger("database")

_ENV_URL_VAR = "ITB_DATABASE_URL"
_DEFAULT_URL = "sqlite:///itb.db"


class Database:
    """Owns the engine and hands out sessions.

    :param url: SQLAlchemy URL. If None, uses ``$ITB_DATABASE_URL`` or a local
        SQLite file.
    :param echo: If True, log all SQL (debugging).
    :param create: If True (default), create tables on construction.
    """

    def __init__(
        self,
        url: str | None = None,
        *,
        echo: bool = False,
        create: bool = True,
    ) -> None:
        self.url = url or os.environ.get(_ENV_URL_VAR, _DEFAULT_URL)
        # check_same_thread=False lets a SQLite engine be shared across threads
        # (e.g. FastAPI's threadpool). Harmless for other dialects.
        is_sqlite = self.url.startswith("sqlite")
        is_memory = is_sqlite and (":memory:" in self.url or self.url == "sqlite://")
        connect_args = {"check_same_thread": False} if is_sqlite else {}
        engine_kwargs: dict = {}
        if is_memory:
            # An in-memory SQLite DB lives inside a single connection. Use a
            # StaticPool so every session (and every thread) shares that one
            # connection -- otherwise each worker thread would get its own empty
            # database and queries would hit "no such table".
            engine_kwargs["poolclass"] = StaticPool
        self.engine = create_engine(
            self.url, echo=echo, future=True, connect_args=connect_args, **engine_kwargs
        )
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)
        if create:
            self.create_all()

    def create_all(self) -> None:
        """Create all tables that do not yet exist."""
        Base.metadata.create_all(self.engine)

    def drop_all(self) -> None:
        """Drop all tables (test/reset helper)."""
        Base.metadata.drop_all(self.engine)

    def session(self) -> Session:
        """Return a new session (caller manages its lifecycle)."""
        return self._session_factory()

    @contextmanager
    def session_scope(self) -> Generator[Session]:
        """Transactional session context: commit on success, rollback on error.

        ::

            with db.session_scope() as s:
                s.add(Trade(...))
        """
        s = self._session_factory()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()
