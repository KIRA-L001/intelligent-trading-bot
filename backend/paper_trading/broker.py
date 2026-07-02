"""The paper broker: realistic simulated execution.

Execution model
---------------
* **Risk gate** -- if a :class:`~backend.risk.RiskEngine` is supplied, every order
  passes :meth:`~backend.risk.RiskEngine.check_order` before acceptance; a denied
  order is rejected with the risk reason and never touches the portfolio.
* **Latency** -- an accepted order becomes *pending* and is eligible to fill only
  from bar ``submit_bar + latency_bars`` onwards.
* **Partial fills** -- at each eligible bar the broker fills ``fill_ratio`` of the
  remaining quantity, so an order can take several bars to complete.
* **Slippage** -- the fill price is moved adverse to the order side by
  ``slippage_rate`` (buys pay more, sells receive less).
* **Fees** -- ``fee_rate`` of the fill notional is charged and flows through to
  the portfolio.
* **Limit orders** -- fill only when the (slipped) price is favourable versus the
  limit.

Bar-driven usage::

    broker.submit(order, price=close, bar_index=i)   # accept / reject / queue
    broker.on_bar(price=close, bar_index=i)           # progress pending fills

For zero-latency, full-fill configs, :meth:`submit` fills immediately so simple
callers need not drive :meth:`on_bar` at all.
"""

from __future__ import annotations

from typing import Any

from backend.broker.base import Broker
from backend.core.logging_setup import get_logger
from backend.domain.enums import OrderType, Side
from backend.domain.order import Fill, Order
from backend.paper_trading.config import ExecutionConfig
from backend.portfolio import Portfolio
from backend.risk import RiskEngine

log = get_logger("paper")


class PaperBroker(Broker):
    """A simulated broker. Default trading mode of the platform.

    :param portfolio: The portfolio to trade (created with default cash if None).
    :param config: Execution modelling parameters.
    :param risk_engine: Optional risk gate every order must pass.
    """

    is_paper = True

    def __init__(
        self,
        portfolio: Portfolio | None = None,
        config: ExecutionConfig | None = None,
        risk_engine: RiskEngine | None = None,
    ) -> None:
        self._portfolio = portfolio or Portfolio()
        self.config = config or ExecutionConfig()
        self.risk_engine = risk_engine
        self._pending: list[tuple[Order, int]] = []  # (order, eligible_bar)
        self.journal: list[Fill] = []
        self._order_seq = 0

    @property
    def portfolio(self) -> Portfolio:
        return self._portfolio

    @property
    def pending_orders(self) -> list[Order]:
        """Orders accepted but not yet fully filled."""
        return [o for o, _ in self._pending]

    # --- Submission ---

    def submit(self, order: Order, price: float, *, bar_index: int | None = None) -> Order:
        """Accept, reject or queue *order*. See module docstring for the model."""
        bar = bar_index if bar_index is not None else 0

        # Risk gate.
        if self.risk_engine is not None:
            prices = {order.symbol: price}
            decision = self.risk_engine.check_order(
                order, self._portfolio, prices, bar_index=bar
            )
            if not decision.allowed:
                order.reject(decision.reason)
                log.info(f"Order {order.id} rejected by risk: {decision.reason}")
                return order

        eligible_bar = bar + self.config.latency_bars
        self._pending.append((order, eligible_bar))

        if self.risk_engine is not None:
            self.risk_engine.record_trade(order.symbol, bar)

        # Fast path: no latency -> attempt to fill on this bar immediately.
        if self.config.latency_bars == 0:
            self._try_fill(order, price, bar)
            self._prune()

        return order

    def on_bar(self, price: float, bar_index: int, symbol: str | None = None) -> None:
        """Progress pending fills at the given bar.

        :param price: Reference price for this bar.
        :param bar_index: Current bar index.
        :param symbol: If given, only orders for this symbol are progressed.
        """
        for order, eligible_bar in list(self._pending):
            if bar_index < eligible_bar:
                continue
            if symbol is not None and order.symbol != symbol:
                continue
            self._try_fill(order, price, bar_index)
        self._prune()

    # --- Fill modelling ---

    def _fill_price(self, side: Side, price: float) -> float:
        """Apply adverse slippage to the reference price."""
        slip = self.config.slippage_rate * price
        return price + slip if side is Side.BUY else price - slip

    def _try_fill(self, order: Order, price: float, bar_index: int) -> None:
        if not order.is_active:
            return

        fill_price = self._fill_price(order.side, price)

        # Limit orders only fill when the slipped price is favourable.
        if order.type is OrderType.LIMIT and order.limit_price is not None:
            if order.side is Side.BUY and fill_price > order.limit_price:
                return
            if order.side is Side.SELL and fill_price < order.limit_price:
                return
            fill_price = order.limit_price  # Fill at the limit price.

        # Slice by the ORIGINAL order quantity so an order completes in a fixed
        # number of bars (1/fill_ratio), rather than shrinking geometrically and
        # never finishing.
        slice_qty = order.quantity * self.config.fill_ratio
        qty = min(slice_qty, order.remaining_quantity)
        # Absorb any final dust so the order closes cleanly.
        if order.remaining_quantity - qty < 1e-9:
            qty = order.remaining_quantity
        if qty <= 0:
            return

        fee = qty * fill_price * self.config.fee_rate
        fill = Fill(
            order_id=order.id,
            symbol=order.symbol,
            side=order.side,
            quantity=qty,
            price=fill_price,
            fee=fee,
            timestamp=bar_index,
        )
        order.apply_fill(fill)
        self._portfolio.apply_fill(fill)
        self.journal.append(fill)

    def _prune(self) -> None:
        """Drop orders that are no longer active from the pending queue."""
        self._pending = [(o, b) for (o, b) in self._pending if o.is_active]

    # --- Convenience ---

    def make_order(
        self,
        symbol: str,
        side: Side,
        quantity: float,
        *,
        type: OrderType = OrderType.MARKET,
        limit_price: float | None = None,
        reason: str | None = None,
    ) -> Order:
        """Create an :class:`Order` with an auto-generated id."""
        self._order_seq += 1
        return Order(
            id=f"paper-{self._order_seq}",
            symbol=symbol,
            side=side,
            quantity=quantity,
            type=type,
            limit_price=limit_price,
            reason=reason,
        )

    def stats(self, prices: dict[str, float]) -> dict[str, Any]:
        """Return execution/journal statistics plus a portfolio snapshot."""
        fills = self.journal
        buys = [f for f in fills if f.side is Side.BUY]
        sells = [f for f in fills if f.side is Side.SELL]
        snap = self._portfolio.snapshot(prices)
        return {
            **snap,
            "num_fills": len(fills),
            "num_buys": len(buys),
            "num_sells": len(sells),
            "total_volume": sum(f.notional for f in fills),
            "pending_orders": len(self.pending_orders),
        }
