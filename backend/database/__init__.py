"""Persistence layer (STEP 16).

SQLAlchemy 2.0 ORM models plus a small :class:`~backend.database.db.Database`
helper that manages the engine and sessions. Defaults to SQLite (file or
in-memory) so it runs with zero infrastructure; point ``ITB_DATABASE_URL`` (or
pass ``url=``) at PostgreSQL for production.
"""

from backend.database.db import Database
from backend.database.models import (
    Base,
    Experiment,
    Prediction,
    RiskLog,
    Signal,
    Trade,
)

__all__ = [
    "Database",
    "Base",
    "Trade",
    "Signal",
    "Prediction",
    "Experiment",
    "RiskLog",
]
