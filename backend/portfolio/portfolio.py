"""Portfolio: cash + positions with equity, exposure and PnL accounting.

The portfolio is the single source of truth for what is held and how much cash
is available. It is updated exclusively by applying :class:`~backend.domain.order.Fill`
objects, which keeps cash and positions consistent by construction (a fill's
signed ``cash_flow`` moves cash; the same fill updates the position).

Valuation methods take a ``prices`` mapping (symbol -> mark price) so the
portfolio never reaches for market data itself and stays deterministic.
"""

from __future__ import annotations

from typing import Any

from backend.domain.order import Fill
from backend.domain.position import Position


class Portfolio:
    """Cash and positions with mark-to-market valuation.

    :param initial_cash: Starting cash balance in the base/quote currency.
    :param base_currency: Label for the cash currency (informational).
    """

    def __init__(self, initial_cash: float = 10_000.0, base_currency: str = "USDT") -> None:
        if initial_cash < 0:
            raise ValueError("initial_cash cannot be negative")
        self.initial_cash = float(initial_cash)
        self.cash = float(initial_cash)
        self.base_currency = base_currency
        self.positions: dict[str, Position] = {}

    # --- Position access ---

    def get_position(self, symbol: str) -> Position:
        """Return the position for *symbol*, creating a flat one if absent."""
        pos = self.positions.get(symbol)
        if pos is None:
            pos = Position(symbol)
            self.positions[symbol] = pos
        return pos

    def position_quantity(self, symbol: str) -> float:
        """Signed quantity held in *symbol* (0.0 if none)."""
        pos = self.positions.get(symbol)
        return pos.quantity if pos else 0.0

    def open_symbols(self) -> list[str]:
        """Symbols with a non-flat position."""
        return [s for s, p in self.positions.items() if not p.is_flat]

    @property
    def open_position_count(self) -> int:
        """Number of symbols with a non-flat position."""
        return len(self.open_symbols())

    # --- Mutation ---

    def apply_fill(self, fill: Fill) -> float:
        """Apply *fill*: move cash and update the position. Return realized PnL.

        :param fill: The execution to apply.
        :return: The gross realized PnL delta produced by the fill.
        """
        self.cash += fill.cash_flow
        pos = self.get_position(fill.symbol)
        return pos.apply_fill(fill)

    # --- Valuation ---

    def positions_value(self, prices: dict[str, float]) -> float:
        """Signed mark-to-market value of all positions.

        :param prices: Mapping of symbol -> mark price. A missing price is
            treated as valuing that position at 0 (caller should supply prices
            for all open symbols).
        """
        total = 0.0
        for symbol, pos in self.positions.items():
            price = prices.get(symbol)
            if price is not None:
                total += pos.market_value(price)
        return total

    def equity(self, prices: dict[str, float]) -> float:
        """Total account value: cash + signed positions value."""
        return self.cash + self.positions_value(prices)

    def unrealized_pnl(self, prices: dict[str, float]) -> float:
        """Sum of unrealized PnL across positions."""
        total = 0.0
        for symbol, pos in self.positions.items():
            price = prices.get(symbol)
            if price is not None:
                total += pos.unrealized_pnl(price)
        return total

    @property
    def realized_pnl(self) -> float:
        """Cumulative realized trading PnL across positions (gross of fees)."""
        return sum(p.realized_pnl for p in self.positions.values())

    @property
    def fees_paid(self) -> float:
        """Cumulative fees paid across positions."""
        return sum(p.fees_paid for p in self.positions.values())

    def total_return(self, prices: dict[str, float]) -> float:
        """Fractional return since inception, e.g. 0.05 == +5%."""
        if self.initial_cash <= 0:
            return 0.0
        return (self.equity(prices) - self.initial_cash) / self.initial_cash

    # --- Exposure ---

    def gross_exposure(self, prices: dict[str, float]) -> float:
        """Sum of absolute position values (long + short magnitudes)."""
        total = 0.0
        for symbol, pos in self.positions.items():
            price = prices.get(symbol)
            if price is not None:
                total += abs(pos.market_value(price))
        return total

    def net_exposure(self, prices: dict[str, float]) -> float:
        """Signed sum of position values (long minus short)."""
        return self.positions_value(prices)

    def gross_exposure_pct(self, prices: dict[str, float]) -> float:
        """Gross exposure as a fraction of current equity."""
        eq = self.equity(prices)
        if eq <= 0:
            return 0.0
        return self.gross_exposure(prices) / eq

    def snapshot(self, prices: dict[str, float]) -> dict[str, Any]:
        """Return a serializable summary of the portfolio at *prices*."""
        return {
            "cash": self.cash,
            "equity": self.equity(prices),
            "realized_pnl": self.realized_pnl,
            "unrealized_pnl": self.unrealized_pnl(prices),
            "fees_paid": self.fees_paid,
            "total_return": self.total_return(prices),
            "gross_exposure": self.gross_exposure(prices),
            "net_exposure": self.net_exposure(prices),
            "open_positions": self.open_position_count,
            "positions": {
                s: {
                    "quantity": p.quantity,
                    "avg_entry_price": p.avg_entry_price,
                    "realized_pnl": p.realized_pnl,
                }
                for s, p in self.positions.items()
                if not p.is_flat
            },
        }
