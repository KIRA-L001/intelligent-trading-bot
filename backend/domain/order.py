"""Order and Fill value objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from backend.domain.enums import OrderStatus, OrderType, Side


@dataclass
class Fill:
    """A single (possibly partial) execution against an order.

    :param order_id: Identifier of the order this fill belongs to.
    :param symbol: Traded symbol.
    :param side: Fill side.
    :param quantity: Filled quantity (always positive).
    :param price: Execution price per unit.
    :param fee: Commission/fee charged for this fill, in quote currency.
    :param timestamp: Caller-supplied execution time (bar time).
    """

    order_id: str
    symbol: str
    side: Side
    quantity: float
    price: float
    fee: float = 0.0
    timestamp: Any = None

    @property
    def notional(self) -> float:
        """Gross value of the fill (quantity * price), excluding fees."""
        return self.quantity * self.price

    @property
    def cash_flow(self) -> float:
        """Signed cash impact including fees.

        Buying spends cash (negative), selling receives cash (positive); the fee
        always reduces cash.
        """
        direction = -self.side.sign  # BUY spends cash, SELL receives cash.
        return direction * self.notional - self.fee


@dataclass
class Order:
    """A trading order and its running fill state.

    :param id: Unique order identifier.
    :param symbol: Symbol to trade.
    :param side: BUY or SELL.
    :param quantity: Requested quantity (positive).
    :param type: MARKET or LIMIT.
    :param limit_price: Required for LIMIT orders; ignored for MARKET.
    :param status: Current lifecycle state.
    :param reason: Optional free-text tag (e.g. strategy name / signal).
    :param created_at: Caller-supplied creation time.
    """

    id: str
    symbol: str
    side: Side
    quantity: float
    type: OrderType = OrderType.MARKET
    limit_price: float | None = None
    status: OrderStatus = OrderStatus.PENDING
    reason: str | None = None
    created_at: Any = None

    filled_quantity: float = 0.0
    avg_fill_price: float = 0.0
    fills: list[Fill] = field(default_factory=list)
    reject_reason: str | None = None

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError(f"Order quantity must be positive, got {self.quantity}")
        if self.type is OrderType.LIMIT and self.limit_price is None:
            raise ValueError("LIMIT order requires a limit_price")

    @property
    def remaining_quantity(self) -> float:
        """Quantity not yet filled."""
        return max(0.0, self.quantity - self.filled_quantity)

    @property
    def is_active(self) -> bool:
        """True if the order can still receive fills."""
        return self.status.is_active

    @property
    def total_fees(self) -> float:
        """Sum of fees across all fills."""
        return sum(f.fee for f in self.fills)

    def apply_fill(self, fill: Fill) -> None:
        """Record a fill and update filled quantity, average price and status.

        :param fill: The execution to apply.
        :raises ValueError: If the fill would over-fill the order or mismatches.
        """
        if fill.side is not self.side:
            raise ValueError("Fill side does not match order side")
        if fill.quantity <= 0:
            raise ValueError("Fill quantity must be positive")
        if fill.quantity - self.remaining_quantity > 1e-9:
            raise ValueError(
                f"Fill quantity {fill.quantity} exceeds remaining "
                f"{self.remaining_quantity}"
            )

        new_filled = self.filled_quantity + fill.quantity
        # Volume-weighted average fill price.
        self.avg_fill_price = (
            self.avg_fill_price * self.filled_quantity + fill.price * fill.quantity
        ) / new_filled
        self.filled_quantity = new_filled
        self.fills.append(fill)

        if self.remaining_quantity <= 1e-9:
            self.status = OrderStatus.FILLED
        else:
            self.status = OrderStatus.PARTIALLY_FILLED

    def reject(self, reason: str) -> None:
        """Mark the order rejected with a reason."""
        self.status = OrderStatus.REJECTED
        self.reject_reason = reason

    def cancel(self) -> None:
        """Cancel the order if it is still active."""
        if self.status.is_active:
            self.status = OrderStatus.CANCELED
