"""Tests for walk-forward validation and Monte-Carlo analysis."""

import pytest

from backend.backtesting.engine import Bar
from backend.backtesting.walkforward import (
    make_windows,
    monte_carlo,
    walk_forward,
)
from backend.domain import Side
from backend.paper_trading import ExecutionConfig


def _bars(prices):
    return [
        Bar(timestamp=i, open=p, high=p, low=p, close=p, symbol="BTCUSDT")
        for i, p in enumerate(prices)
    ]


# --- Windows ---


def test_rolling_windows():
    w = make_windows(10, train_size=4, test_size=2)
    # test starts at 4, 6, 8; each needs test_size room.
    assert w == [(0, 4, 4, 6), (2, 6, 6, 8), (4, 8, 8, 10)]


def test_anchored_windows_expand():
    w = make_windows(10, train_size=4, test_size=2, anchored=True)
    assert w == [(0, 4, 4, 6), (0, 6, 6, 8), (0, 8, 8, 10)]


def test_windows_reject_bad_sizes():
    with pytest.raises(ValueError):
        make_windows(10, train_size=0, test_size=2)


def test_windows_empty_when_insufficient_data():
    assert make_windows(3, train_size=4, test_size=2) == []


# --- Walk-forward ---


def test_walk_forward_runs_all_folds_and_calls_on_train():
    def strategy(ctx):
        if ctx.index == 0:
            return [ctx.broker.make_order("BTCUSDT", Side.BUY, 1)]
        return None

    trained_folds = []

    def on_train(train_bars, fold):
        trained_folds.append((fold, len(train_bars)))

    bars = _bars(list(range(100, 120)))  # 20 bars
    res = walk_forward(
        bars,
        strategy,
        train_size=8,
        test_size=4,
        on_train=on_train,
        execution=ExecutionConfig(fee_rate=0, slippage_rate=0),
    )
    assert res.num_folds == 3
    assert trained_folds == [(0, 8), (1, 8), (2, 8)]
    assert res.combined_metrics is not None
    d = res.to_dict()
    assert d["num_folds"] == 3
    assert len(d["folds"]) == 3


def test_walk_forward_fresh_risk_engine_per_fold():
    from backend.risk import RiskEngine, RiskLimits

    engines = []

    def factory():
        e = RiskEngine(RiskLimits())
        engines.append(e)
        return e

    bars = _bars(list(range(100, 116)))  # 16 bars
    walk_forward(
        bars,
        lambda ctx: None,
        train_size=4,
        test_size=4,
        risk_engine_factory=factory,
    )
    # One fresh engine per fold (3 folds: test starts 4, 8, 12).
    assert len(engines) == 3


# --- Monte Carlo ---


def test_monte_carlo_all_winning_trades():
    mc = monte_carlo([10, 10, 10], num_simulations=200, seed=1)
    assert mc.num_simulations == 200
    assert mc.mean_total_pnl == pytest.approx(30)  # only 10s -> always 30
    assert mc.prob_profit == 1.0
    assert mc.mean_max_drawdown == 0.0


def test_monte_carlo_mixed_trades_distribution():
    mc = monte_carlo([100, -50, 100, -50], num_simulations=1000, seed=7)
    assert mc.pnl_p05 <= mc.median_total_pnl <= mc.pnl_p95
    assert 0.0 <= mc.prob_profit <= 1.0
    assert mc.max_drawdown_p95 >= mc.mean_max_drawdown - 1e-9


def test_monte_carlo_reproducible():
    a = monte_carlo([5, -3, 8, -2], num_simulations=100, seed=123)
    b = monte_carlo([5, -3, 8, -2], num_simulations=100, seed=123)
    assert a.to_dict() == b.to_dict()


def test_monte_carlo_empty_safe():
    mc = monte_carlo([], num_simulations=100)
    assert mc.num_simulations == 0
    assert mc.prob_profit == 0.0
