"""Trading domain value objects shared across risk, portfolio and execution.

These are plain, dependency-light dataclasses and enums (standard library only).
Monetary amounts use ``float`` for consistency with the pandas/ML pipeline; the
platform is a research/paper-trading system, not an exchange ledger.

Timestamps are always supplied explicitly by the caller (typically the timestamp
of the current data bar) rather than read from a wall clock, so all logic is
deterministic and testable.
"""

from backend.domain.enums import OrderStatus, OrderType, Side
from backend.domain.order import Fill, Order
from backend.domain.position import Position

__all__ = [
    "Side",
    "OrderType",
    "OrderStatus",
    "Order",
    "Fill",
    "Position",
]
