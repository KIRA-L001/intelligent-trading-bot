"""The risk engine: position sizing and pre-trade checks.

Design
------
The engine is a pure decision function over explicit inputs. It never mutates the
portfolio and never reads a clock or market feed itself -- callers pass the
portfolio, a ``prices`` mapping and (for loss/cooldown checks) the current bar
timestamp and a rolling equity high-water mark. That makes every decision
reproducible in a unit test.

Two entry points:

* :meth:`RiskEngine.size_order` -- how large a position to take given the account
  equity, the entry price and (optionally) a stop distance. Uses fixed-fractional
  risk sizing when a stop is provided, otherwise a notional cap.
* :meth:`RiskEngine.check_order` -- run every enabled limit against a proposed
  order and return an allow/deny :class:`RiskDecision`. This is the gate every
  order must pass.

The kill switch is a sticky flag: once tripped (manually or by a breached loss
limit) it denies all orders until explicitly reset.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.core.logging_setup import get_logger
from backend.domain.order import Order
from backend.portfolio import Portfolio
from backend.risk.config import RiskLimits

log = get_logger("risk")


@dataclass
class RiskDecision:
    """Outcome of a risk check.

    :param allowed: Whether the order may proceed.
    :param reason: Human-readable explanation (why denied, or "ok").
    :param checks: Per-check results, for transparency/auditing.
    """

    allowed: bool
    reason: str = "ok"
    checks: dict[str, bool] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.allowed


class RiskEngine:
    """Stateful risk gate. One instance per trading account/session.

    :param limits: The configured :class:`RiskLimits`.
    """

    def __init__(self, limits: RiskLimits | None = None) -> None:
        self.limits = limits or RiskLimits()
        self._kill_switch = False
        self._kill_reason: str | None = None
        self._last_trade_bar: dict[str, int] = {}

    # --- Kill switch ---

    @property
    def kill_switch_active(self) -> bool:
        """True if the kill switch is engaged (all orders denied)."""
        return self._kill_switch

    def trip_kill_switch(self, reason: str) -> None:
        """Engage the kill switch; all subsequent orders are denied."""
        if not self._kill_switch:
            log.warning(f"Kill switch tripped: {reason}")
        self._kill_switch = True
        self._kill_reason = reason

    def reset_kill_switch(self) -> None:
        """Disengage the kill switch."""
        self._kill_switch = False
        self._kill_reason = None

    def record_trade(self, symbol: str, bar_index: int) -> None:
        """Record that a trade occurred for *symbol* at *bar_index* (cooldown)."""
        self._last_trade_bar[symbol] = bar_index

    # --- Sizing ---

    def size_order(
        self,
        *,
        equity: float,
        entry_price: float,
        stop_price: float | None = None,
    ) -> float:
        """Return a position quantity for a new trade.

        If *stop_price* is given, uses fixed-fractional risk sizing:
        ``quantity = (equity * risk_per_trade) / |entry - stop|``. Otherwise
        falls back to a notional cap of ``max_position_pct`` of equity.

        The result is additionally capped by ``max_position_pct`` in both cases.

        :param equity: Account equity to size against.
        :param entry_price: Expected entry price (> 0).
        :param stop_price: Optional stop price for risk-based sizing.
        :return: A non-negative quantity (0.0 if inputs make sizing impossible).
        """
        if equity <= 0 or entry_price <= 0:
            return 0.0

        if stop_price is not None and abs(entry_price - stop_price) > 1e-12:
            risk_amount = equity * self.limits.risk_per_trade
            quantity = risk_amount / abs(entry_price - stop_price)
        else:
            pct = self.limits.max_position_pct or self.limits.risk_per_trade
            quantity = (equity * pct) / entry_price

        # Cap by max_position_pct notional.
        if self.limits.max_position_pct is not None:
            max_qty = (equity * self.limits.max_position_pct) / entry_price
            quantity = min(quantity, max_qty)

        return max(0.0, quantity)

    # --- Pre-trade checks ---

    def check_order(
        self,
        order: Order,
        portfolio: Portfolio,
        prices: dict[str, float],
        *,
        bar_index: int | None = None,
        equity_high_water_mark: float | None = None,
        period_start_equity: dict[str, float] | None = None,
    ) -> RiskDecision:
        """Run all enabled checks against *order*. Return a :class:`RiskDecision`.

        :param order: The proposed order.
        :param portfolio: Current portfolio (not mutated).
        :param prices: symbol -> mark price (must include the order's symbol).
        :param bar_index: Current bar index, for the cooldown check.
        :param equity_high_water_mark: Peak equity so far, for drawdown.
        :param period_start_equity: Optional mapping with ``"day"``/``"week"``/
            ``"month"`` equity baselines, for loss-limit checks.
        :return: An allow/deny decision with per-check detail.
        """
        checks: dict[str, bool] = {}

        # 0. Kill switch -- overrides everything.
        if self._kill_switch:
            return RiskDecision(False, f"kill switch active: {self._kill_reason}", {"kill_switch": False})

        price = prices.get(order.symbol)
        if price is None or price <= 0:
            return RiskDecision(False, f"no valid price for {order.symbol}", {"price": False})

        equity = portfolio.equity(prices)
        notional = order.quantity * price

        # 1. Minimum order notional (reject dust).
        ok = notional >= self.limits.min_order_notional
        checks["min_notional"] = ok
        if not ok:
            return RiskDecision(False, f"order notional {notional:.2f} below minimum", checks)

        # 2. Per-position size cap.
        if self.limits.max_position_pct is not None:
            projected = self._projected_position_notional(order, portfolio, price)
            cap = equity * self.limits.max_position_pct
            ok = projected <= cap + 1e-9
            checks["max_position"] = ok
            if not ok:
                return RiskDecision(
                    False,
                    f"position notional {projected:.2f} exceeds cap {cap:.2f}",
                    checks,
                )

        # 3. Gross exposure cap.
        if self.limits.max_gross_exposure_pct is not None:
            projected_gross = self._projected_gross_exposure(order, portfolio, prices, price)
            cap = equity * self.limits.max_gross_exposure_pct
            ok = projected_gross <= cap + 1e-9
            checks["gross_exposure"] = ok
            if not ok:
                return RiskDecision(
                    False,
                    f"gross exposure {projected_gross:.2f} exceeds cap {cap:.2f}",
                    checks,
                )

        # 4. Max open trades (only when opening a new symbol).
        if self.limits.max_open_trades is not None:
            opens_new = portfolio.position_quantity(order.symbol) == 0.0
            ok = not opens_new or portfolio.open_position_count < self.limits.max_open_trades
            checks["max_open_trades"] = ok
            if not ok:
                return RiskDecision(False, "max open trades reached", checks)

        # 5. Cooldown.
        if self.limits.cooldown_bars > 0 and bar_index is not None:
            last = self._last_trade_bar.get(order.symbol)
            ok = last is None or (bar_index - last) >= self.limits.cooldown_bars
            checks["cooldown"] = ok
            if not ok:
                return RiskDecision(False, "cooldown period active", checks)

        # 6. Drawdown limit.
        if self.limits.max_drawdown_pct is not None and equity_high_water_mark:
            dd = (equity_high_water_mark - equity) / equity_high_water_mark
            ok = dd <= self.limits.max_drawdown_pct
            checks["max_drawdown"] = ok
            if not ok:
                self.trip_kill_switch(f"max drawdown {dd:.1%} breached")
                return RiskDecision(False, f"max drawdown {dd:.1%} breached", checks)

        # 7. Periodic loss limits.
        if period_start_equity:
            for period, limit in (
                ("day", self.limits.daily_loss_limit),
                ("week", self.limits.weekly_loss_limit),
                ("month", self.limits.monthly_loss_limit),
            ):
                base = period_start_equity.get(period)
                if limit is None or not base:
                    continue
                loss = (base - equity) / base
                ok = loss <= limit
                checks[f"{period}_loss"] = ok
                if not ok:
                    return RiskDecision(False, f"{period} loss {loss:.1%} exceeds limit", checks)

        return RiskDecision(True, "ok", checks)

    # --- Helpers ---

    @staticmethod
    def _projected_position_notional(order: Order, portfolio: Portfolio, price: float) -> float:
        """Absolute notional of the position after the order fills."""
        current = portfolio.position_quantity(order.symbol)
        delta = order.side.sign * order.quantity
        return abs(current + delta) * price

    def _projected_gross_exposure(
        self, order: Order, portfolio: Portfolio, prices: dict[str, float], price: float
    ) -> float:
        """Gross exposure after the order fills (other positions unchanged)."""
        gross = 0.0
        for symbol, pos in portfolio.positions.items():
            if symbol == order.symbol:
                continue
            p = prices.get(symbol)
            if p is not None:
                gross += abs(pos.market_value(p))
        gross += self._projected_position_notional(order, portfolio, price)
        return gross
