"""Event-driven backtest engine.

The engine walks a series of :class:`Bar` objects in time order. At each bar it:

1. progresses any pending fills on the :class:`~backend.paper_trading.PaperBroker`
   (so latency and partial fills play out realistically);
2. calls the user *strategy* callback, which may return orders to submit;
3. submits those orders through the broker (which applies the risk gate, fees and
   slippage);
4. records the mark-to-market equity for the metrics.

The strategy is any callable ``strategy(ctx) -> list[Order] | None`` where ``ctx``
is a :class:`StrategyContext` exposing the current bar, bar index, broker and
portfolio. This keeps the engine agnostic to *how* signals are produced -- an ML
pipeline, a rule, or a plugin strategy can all drive it.

No pandas dependency: bars are plain objects, so the engine runs anywhere.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from backend.backtesting.metrics import PerformanceMetrics, compute_metrics
from backend.core.logging_setup import get_logger
from backend.domain.order import Order
from backend.paper_trading import ExecutionConfig, PaperBroker
from backend.portfolio import Portfolio
from backend.risk import RiskEngine

log = get_logger("backtest")


@dataclass
class Bar:
    """A single OHLCV bar.

    :param timestamp: Bar time (any comparable/serializable value).
    :param open, high, low, close: Prices.
    :param volume: Traded volume.
    :param symbol: Instrument symbol.
    :param features: Optional per-bar feature/prediction mapping for strategies.
    """

    timestamp: Any
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    symbol: str = ""
    features: dict[str, Any] = field(default_factory=dict)


@dataclass
class StrategyContext:
    """What a strategy callback receives at each bar."""

    bar: Bar
    index: int
    broker: PaperBroker
    portfolio: Portfolio

    def price(self) -> float:
        """Convenience: the current bar's close price."""
        return self.bar.close


Strategy = Callable[[StrategyContext], "list[Order] | None"]


@dataclass
class BacktestResult:
    """The outcome of a backtest run."""

    metrics: PerformanceMetrics
    equity_curve: list[float]
    timestamps: list[Any]
    trade_pnls: list[float]
    final_portfolio: dict[str, Any]
    num_orders: int
    num_rejected: int

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable summary."""
        return {
            "metrics": self.metrics.to_dict(),
            "equity_curve": self.equity_curve,
            "timestamps": [str(t) for t in self.timestamps],
            "trade_pnls": self.trade_pnls,
            "final_portfolio": self.final_portfolio,
            "num_orders": self.num_orders,
            "num_rejected": self.num_rejected,
        }


class Backtest:
    """Configurable event-driven backtest over a sequence of bars.

    :param strategy: Callback producing orders per bar.
    :param initial_cash: Starting cash.
    :param execution: Execution model (fees/slippage/latency/partials).
    :param risk_limits: Optional risk engine limits.
    :param periods_per_year: Bars per year for annualized metrics.
    """

    def __init__(
        self,
        strategy: Strategy,
        *,
        initial_cash: float = 10_000.0,
        execution: ExecutionConfig | None = None,
        risk_engine: RiskEngine | None = None,
        periods_per_year: int = 252,
    ) -> None:
        self.strategy = strategy
        self.initial_cash = initial_cash
        self.execution = execution or ExecutionConfig()
        self.risk_engine = risk_engine
        self.periods_per_year = periods_per_year

    def run(self, bars: Sequence[Bar]) -> BacktestResult:
        """Execute the backtest over *bars* and return a :class:`BacktestResult`."""
        portfolio = Portfolio(self.initial_cash)
        broker = PaperBroker(portfolio, self.execution, self.risk_engine)

        equity_curve: list[float] = []
        timestamps: list[Any] = []
        # Track realized PnL deltas as trades close, for per-trade metrics.
        realized_before = 0.0
        trade_pnls: list[float] = []
        num_orders = 0
        num_rejected = 0

        for i, bar in enumerate(bars):
            price = bar.close
            symbol = bar.symbol or "ASSET"

            # 1. Progress pending fills for this symbol at the new bar.
            broker.on_bar(price=price, bar_index=i, symbol=symbol)

            # 2. Ask the strategy for orders.
            ctx = StrategyContext(bar=bar, index=i, broker=broker, portfolio=portfolio)
            orders = self.strategy(ctx) or []

            # 3. Submit them.
            for order in orders:
                num_orders += 1
                broker.submit(order, price=price, bar_index=i)
                if order.status.value == "rejected":
                    num_rejected += 1

            # Capture realized-PnL deltas produced this bar as "trades".
            realized_now = portfolio.realized_pnl
            if abs(realized_now - realized_before) > 1e-12:
                trade_pnls.append(realized_now - realized_before)
                realized_before = realized_now

            # 4. Record equity.
            equity_curve.append(portfolio.equity({symbol: price}))
            timestamps.append(bar.timestamp)

        last_prices = {}
        if bars:
            last = bars[-1]
            last_prices = {last.symbol or "ASSET": last.close}

        metrics = compute_metrics(
            equity_curve, trade_pnls, periods_per_year=self.periods_per_year
        )

        return BacktestResult(
            metrics=metrics,
            equity_curve=equity_curve,
            timestamps=timestamps,
            trade_pnls=trade_pnls,
            final_portfolio=portfolio.snapshot(last_prices),
            num_orders=num_orders,
            num_rejected=num_rejected,
        )
