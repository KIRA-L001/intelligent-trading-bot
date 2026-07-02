"""Position value object with realized/unrealized PnL accounting.

Quantity is *signed*: positive is long, negative is short. Applying a fill
handles the three cases correctly:

* **increase** (fill in the same direction): update the volume-weighted average
  entry price;
* **reduce / close** (fill in the opposite direction, up to the current size):
  realize PnL on the closed quantity, keep the average entry for any remainder;
* **flip** (opposite fill larger than the current size): close the whole current
  position (realizing its PnL) and open a new one at the fill price for the
  excess.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.domain.order import Fill


@dataclass
class Position:
    """A signed position in one symbol with PnL accounting.

    :param symbol: The instrument symbol.
    :param quantity: Signed size (positive long, negative short).
    :param avg_entry_price: Volume-weighted average entry price of the open size.
    :param realized_pnl: Cumulative realized trading PnL, gross of fees.
    :param fees_paid: Cumulative fees paid on this position's fills.
    """

    symbol: str
    quantity: float = 0.0
    avg_entry_price: float = 0.0
    realized_pnl: float = 0.0
    fees_paid: float = 0.0

    @property
    def is_flat(self) -> bool:
        """True if there is no open position."""
        return abs(self.quantity) < 1e-12

    @property
    def is_long(self) -> bool:
        return self.quantity > 1e-12

    @property
    def is_short(self) -> bool:
        return self.quantity < -1e-12

    @property
    def direction(self) -> int:
        """+1 if long, -1 if short, 0 if flat."""
        if self.is_long:
            return 1
        if self.is_short:
            return -1
        return 0

    @property
    def net_realized_pnl(self) -> float:
        """Realized trading PnL net of fees."""
        return self.realized_pnl - self.fees_paid

    def market_value(self, price: float) -> float:
        """Signed mark-to-market value of the position at *price*."""
        return self.quantity * price

    def unrealized_pnl(self, price: float) -> float:
        """Unrealized PnL at *price* for the currently open size (gross)."""
        if self.is_flat:
            return 0.0
        return (price - self.avg_entry_price) * self.quantity

    def apply_fill(self, fill: Fill) -> float:
        """Apply *fill* to the position and return the realized PnL delta (gross).

        :param fill: The execution to apply (its side determines direction).
        :return: The gross realized PnL produced by this fill (0.0 if the fill
            only increases the position).
        """
        self.fees_paid += fill.fee

        signed_fill = fill.side.sign * fill.quantity
        current = self.quantity
        realized_delta = 0.0

        if abs(current) < 1e-12:
            # Opening from flat.
            self.quantity = signed_fill
            self.avg_entry_price = fill.price
            return 0.0

        same_direction = (current > 0) == (signed_fill > 0)

        if same_direction:
            # Increasing: volume-weighted average entry.
            new_qty = current + signed_fill
            self.avg_entry_price = (
                self.avg_entry_price * abs(current) + fill.price * fill.quantity
            ) / abs(new_qty)
            self.quantity = new_qty
            return 0.0

        # Opposite direction: closing some/all, possibly flipping.
        closing_qty = min(abs(current), fill.quantity)
        # Realized PnL for the closed quantity, signed by the current direction.
        realized_delta = (fill.price - self.avg_entry_price) * closing_qty * (
            1 if current > 0 else -1
        )
        self.realized_pnl += realized_delta

        new_qty = current + signed_fill
        if abs(new_qty) < 1e-12:
            # Fully closed.
            self.quantity = 0.0
            self.avg_entry_price = 0.0
        elif (new_qty > 0) == (current > 0):
            # Partially closed, same direction remains; entry price unchanged.
            self.quantity = new_qty
        else:
            # Flipped: new position opened at the fill price for the excess.
            self.quantity = new_qty
            self.avg_entry_price = fill.price

        return realized_delta
