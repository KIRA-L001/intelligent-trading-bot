"""Enumerations for the trading domain."""

from __future__ import annotations

from enum import StrEnum


class Side(StrEnum):
    """Order/trade side."""

    BUY = "buy"
    SELL = "sell"

    @property
    def sign(self) -> int:
        """+1 for BUY, -1 for SELL. Useful for signed quantity arithmetic."""
        return 1 if self is Side.BUY else -1

    def opposite(self) -> Side:
        """Return the opposite side."""
        return Side.SELL if self is Side.BUY else Side.BUY


class OrderType(StrEnum):
    """Supported order types."""

    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(StrEnum):
    """Lifecycle state of an order."""

    PENDING = "pending"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELED = "canceled"

    @property
    def is_terminal(self) -> bool:
        """True if the order will not change further."""
        return self in (OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELED)

    @property
    def is_active(self) -> bool:
        """True if the order can still receive fills."""
        return self in (OrderStatus.PENDING, OrderStatus.PARTIALLY_FILLED)
