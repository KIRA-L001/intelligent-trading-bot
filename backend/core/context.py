"""Dependency-injection context.

The legacy ``service.App`` is a global God-object: it mixes constant
configuration, mutable runtime state, account balances, the scheduler and the
event loop as class attributes that every layer reaches into via
``from service.App import *``. That makes the code impossible to unit-test in
isolation and impossible to run for more than one symbol/strategy at a time.

:class:`AppContext` is the replacement seed. It is an ordinary object that
*groups* the same responsibilities behind an explicit, injectable handle:

* ``config``   -- the (validated) configuration dict.
* ``state``    -- a :class:`ServerState` holding mutable runtime status.
* ``model_store`` / ``analyzer`` -- collaborators wired in at startup.

This module is additive and dependency-light: it does not import pandas, the ML
stack, or ``service.App``. Later phases migrate call sites from the global to an
injected ``AppContext``; nothing is forced to change yet.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.core.config import load_config


@dataclass
class ServerState:
    """Mutable runtime state of a running trading service.

    Mirrors the ad-hoc status attributes on ``service.App`` but as an owned,
    testable object. A status of ``0`` (or falsy) means "OK"; any truthy value
    describes a problem that blocks trading.
    """

    # Problem flags. 0/None/"" == ok; non-empty == error description.
    error_status: Any = 0  # Network/connection/exception issues.
    server_status: Any = 0  # Venue availability (maintenance/down).
    account_status: Any = 0  # Account issues (funds/suspended).
    trade_state_status: Any = 0  # Internal trade-logic inconsistency.

    # Trading status/state.
    status: Any = None  # BOUGHT, SOLD, BUYING, SELLING.
    order: Any = None  # Latest or current order.
    order_time: Any = None  # Order submission time.
    transaction: Any = None  # Latest (simulated) transaction.

    # Latest analysis frame (kept as Any to avoid a pandas import here).
    df: Any = None

    def data_provider_problems_exist(self) -> bool:
        """True if data cannot be reliably retrieved (network or venue down)."""
        return bool(self.error_status) or bool(self.server_status)

    def problems_exist(self) -> bool:
        """True if anything blocks trading (data, account or trade-state)."""
        return (
            bool(self.error_status)
            or bool(self.server_status)
            or bool(self.account_status)
            or bool(self.trade_state_status)
        )


@dataclass
class AppContext:
    """Injectable container for configuration, state and collaborators.

    Prefer passing an ``AppContext`` explicitly instead of reaching into a
    global. Construct one with :meth:`from_config_file` or directly from a dict.
    """

    config: dict[str, Any] = field(default_factory=dict)
    state: ServerState = field(default_factory=ServerState)
    model_store: Any = None
    analyzer: Any = None

    @classmethod
    def from_config_file(cls, path: str, *, validate: bool = True) -> AppContext:
        """Build a context by loading and (optionally) validating a config file.

        :param path: Path to a JSONC configuration file.
        :param validate: Whether to validate against the schema (default True).
        :return: A new :class:`AppContext`.
        """
        config = load_config(path, validate=validate)
        return cls(config=config)

    # --- Convenience accessors (thin, explicit) ---

    def get(self, key: str, default: Any = None) -> Any:
        """Read a configuration value."""
        return self.config.get(key, default)

    @property
    def symbol(self) -> str:
        """Configured trading symbol."""
        return self.config.get("symbol", "")

    @property
    def freq(self) -> str:
        """Configured data frequency (pandas frequency string)."""
        return self.config.get("freq", "")

    @property
    def is_train(self) -> bool:
        """Whether the context is in offline/train mode (default False = predict)."""
        return bool(self.config.get("train", False))
