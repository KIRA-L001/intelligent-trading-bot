"""FastAPI application layer (STEP 14).

Exposes the platform over HTTP: health, signals, portfolio, paper-trading and
backtesting. The app is built by :func:`~backend.api.app.create_app`, which wires
in a :class:`~backend.database.Database` and an in-process paper-trading session
so the API is fully functional out of the box (PAPER mode by default).
"""

from backend.api.app import create_app

__all__ = ["create_app"]
