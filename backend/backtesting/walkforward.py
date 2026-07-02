"""Walk-forward validation and Monte-Carlo robustness analysis.

Walk-forward
------------
Splits the data into consecutive ``(train, test)`` windows and evaluates the
strategy on each *out-of-sample* test window. This mirrors the legacy
``scripts/predict_rolling.py`` idea (periodic re-fit, predict forward on unseen
data) but at the backtest level. Two schemes:

* **rolling** -- fixed-size train window that slides forward;
* **anchored** -- train window grows from a fixed start (expanding window).

The engine here does not itself re-train ML models; it hands each window's train
range to an optional ``on_train`` callback (where a caller can fit a model) and
then backtests the test range. That keeps this module dependency-light while
supporting the full retrain-then-test loop.

Monte-Carlo
-----------
Resamples the sequence of trade PnLs (bootstrap with replacement) to build a
distribution of outcomes, giving confidence bounds on return and drawdown rather
than a single point estimate. Randomness is seeded and injected, so results are
reproducible.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from backend.backtesting.engine import Backtest, BacktestResult, Bar, Strategy
from backend.backtesting.metrics import PerformanceMetrics, compute_metrics, max_drawdown
from backend.paper_trading import ExecutionConfig
from backend.risk import RiskEngine


@dataclass
class WalkForwardWindow:
    """One walk-forward fold."""

    fold: int
    train_start: int
    train_end: int  # exclusive
    test_start: int
    test_end: int  # exclusive
    result: BacktestResult


@dataclass
class WalkForwardResult:
    """Aggregate of all out-of-sample folds."""

    windows: list[WalkForwardWindow] = field(default_factory=list)
    combined_metrics: PerformanceMetrics | None = None

    @property
    def num_folds(self) -> int:
        return len(self.windows)

    def to_dict(self) -> dict[str, Any]:
        return {
            "num_folds": self.num_folds,
            "combined_metrics": self.combined_metrics.to_dict()
            if self.combined_metrics
            else None,
            "folds": [
                {
                    "fold": w.fold,
                    "train": [w.train_start, w.train_end],
                    "test": [w.test_start, w.test_end],
                    "metrics": w.result.metrics.to_dict(),
                }
                for w in self.windows
            ],
        }


def make_windows(
    n: int,
    *,
    train_size: int,
    test_size: int,
    anchored: bool = False,
) -> list[tuple[int, int, int, int]]:
    """Compute ``(train_start, train_end, test_start, test_end)`` index tuples.

    :param n: Total number of bars.
    :param train_size: Number of bars in each train window.
    :param test_size: Number of bars in each test window.
    :param anchored: If True, the train window expands from 0; else it rolls.
    :raises ValueError: If sizes are non-positive or exceed the data.
    """
    if train_size <= 0 or test_size <= 0:
        raise ValueError("train_size and test_size must be positive")
    windows: list[tuple[int, int, int, int]] = []
    test_start = train_size
    while test_start + test_size <= n:
        train_start = 0 if anchored else test_start - train_size
        windows.append((train_start, test_start, test_start, test_start + test_size))
        test_start += test_size
    return windows


def walk_forward(
    bars: Sequence[Bar],
    strategy: Strategy,
    *,
    train_size: int,
    test_size: int,
    anchored: bool = False,
    initial_cash: float = 10_000.0,
    execution: ExecutionConfig | None = None,
    risk_engine_factory: Callable[[], RiskEngine] | None = None,
    on_train: Callable[[Sequence[Bar], int], None] | None = None,
    periods_per_year: int = 252,
) -> WalkForwardResult:
    """Run a walk-forward backtest over *bars*.

    :param bars: Full ordered bar series.
    :param strategy: Strategy callback (see :mod:`backend.backtesting.engine`).
    :param train_size: Bars per train window.
    :param test_size: Bars per test (out-of-sample) window.
    :param anchored: Expanding (True) vs rolling (False) train window.
    :param initial_cash: Starting cash for each fold.
    :param execution: Execution model.
    :param risk_engine_factory: Optional factory producing a *fresh* risk engine
        per fold (so kill-switch state does not leak between folds).
    :param on_train: Optional callback ``(train_bars, fold)`` for model re-fit.
    :param periods_per_year: For annualized metrics.
    :return: A :class:`WalkForwardResult`.
    """
    result = WalkForwardResult()
    index_tuples = make_windows(
        len(bars), train_size=train_size, test_size=test_size, anchored=anchored
    )

    combined_equity: list[float] = []
    combined_trades: list[float] = []

    for fold, (tr_start, tr_end, te_start, te_end) in enumerate(index_tuples):
        if on_train is not None:
            on_train(bars[tr_start:tr_end], fold)

        risk_engine = risk_engine_factory() if risk_engine_factory else None
        bt = Backtest(
            strategy,
            initial_cash=initial_cash,
            execution=execution,
            risk_engine=risk_engine,
            periods_per_year=periods_per_year,
        )
        fold_result = bt.run(bars[te_start:te_end])
        result.windows.append(
            WalkForwardWindow(fold, tr_start, tr_end, te_start, te_end, fold_result)
        )
        combined_equity.extend(fold_result.equity_curve)
        combined_trades.extend(fold_result.trade_pnls)

    result.combined_metrics = compute_metrics(
        combined_equity, combined_trades, periods_per_year=periods_per_year
    )
    return result


@dataclass
class MonteCarloResult:
    """Distribution summary from bootstrapped trade sequences."""

    num_simulations: int
    mean_total_pnl: float
    median_total_pnl: float
    pnl_p05: float
    pnl_p95: float
    mean_max_drawdown: float
    max_drawdown_p95: float
    prob_profit: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "num_simulations": self.num_simulations,
            "mean_total_pnl": self.mean_total_pnl,
            "median_total_pnl": self.median_total_pnl,
            "pnl_p05": self.pnl_p05,
            "pnl_p95": self.pnl_p95,
            "mean_max_drawdown": self.mean_max_drawdown,
            "max_drawdown_p95": self.max_drawdown_p95,
            "prob_profit": self.prob_profit,
        }


def _percentile(sorted_values: list[float], q: float) -> float:
    """Linear-interpolation percentile of an already-sorted list (q in [0, 1])."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = q * (len(sorted_values) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = pos - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def monte_carlo(
    trade_pnls: Sequence[float],
    *,
    num_simulations: int = 1000,
    starting_equity: float = 10_000.0,
    seed: int = 42,
) -> MonteCarloResult:
    """Bootstrap the trade sequence to estimate outcome distribution.

    Each simulation reshuffles/resamples the trades with replacement, builds the
    cumulative equity path and records total PnL and max drawdown.

    :param trade_pnls: Realized PnL per closed trade.
    :param num_simulations: Number of bootstrap paths.
    :param starting_equity: Equity the paths start from (for drawdown scaling).
    :param seed: RNG seed for reproducibility.
    :return: A :class:`MonteCarloResult`.
    """
    trades = list(trade_pnls)
    if not trades:
        return MonteCarloResult(0, 0, 0, 0, 0, 0, 0, 0.0)

    rng = random.Random(seed)
    total_pnls: list[float] = []
    drawdowns: list[float] = []
    profits = 0

    for _ in range(num_simulations):
        sample = [rng.choice(trades) for _ in trades]
        equity = starting_equity
        curve = [equity]
        for pnl in sample:
            equity += pnl
            curve.append(equity)
        total = curve[-1] - starting_equity
        total_pnls.append(total)
        if total > 0:
            profits += 1
        dd, _ = max_drawdown(curve)
        drawdowns.append(dd)

    total_pnls.sort()
    drawdowns.sort()
    return MonteCarloResult(
        num_simulations=num_simulations,
        mean_total_pnl=sum(total_pnls) / len(total_pnls),
        median_total_pnl=_percentile(total_pnls, 0.5),
        pnl_p05=_percentile(total_pnls, 0.05),
        pnl_p95=_percentile(total_pnls, 0.95),
        mean_max_drawdown=sum(drawdowns) / len(drawdowns),
        max_drawdown_p95=_percentile(drawdowns, 0.95),
        prob_profit=profits / num_simulations,
    )
