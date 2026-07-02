"""Tests for backtest performance metrics."""

import math

import pytest

from backend.backtesting.metrics import (
    compute_metrics,
    max_drawdown,
    profit_factor,
    sharpe_ratio,
    sortino_ratio,
)


def test_max_drawdown_simple():
    # Peak 100 -> trough 80 == 20% drawdown.
    curve = [100, 110, 90, 80, 120]
    dd, duration = max_drawdown(curve)
    # Peak is 110, trough 80 -> (110-80)/110 = 0.2727...
    assert dd == pytest.approx(30 / 110)
    assert duration == 2  # bars below peak before recovery


def test_max_drawdown_monotonic_up_is_zero():
    dd, duration = max_drawdown([100, 101, 102, 103])
    assert dd == 0.0
    assert duration == 0


def test_sharpe_zero_when_flat():
    assert sharpe_ratio([0.0, 0.0, 0.0]) == 0.0


def test_sharpe_positive_for_steady_gains():
    # Constant positive return -> zero volatility -> guard returns 0.
    assert sharpe_ratio([0.01, 0.01, 0.01]) == 0.0
    # Mixed but positive-mean returns -> positive Sharpe.
    s = sharpe_ratio([0.02, -0.01, 0.03, 0.01], periods_per_year=252)
    assert s > 0


def test_sortino_ignores_upside_volatility():
    returns = [0.02, 0.02, -0.01, 0.03]
    sortino = sortino_ratio(returns)
    sharpe = sharpe_ratio(returns)
    # With limited downside, Sortino should exceed Sharpe.
    assert sortino > sharpe


def test_profit_factor():
    assert profit_factor([10, -5, 20, -5]) == pytest.approx(30 / 10)
    assert profit_factor([10, 20]) == math.inf  # no losses
    assert profit_factor([-1, -2]) == 0.0       # no profits


def test_compute_metrics_full():
    curve = [1000, 1100, 1050, 1200]
    trades = [100, -50, 150]
    m = compute_metrics(curve, trades, periods_per_year=252)
    assert m.total_return == pytest.approx(0.2)
    assert m.num_trades == 3
    assert m.win_rate == pytest.approx(2 / 3)
    assert m.expectancy == pytest.approx(200 / 3)
    assert m.best_trade == 150
    assert m.worst_trade == -50
    assert m.avg_win == pytest.approx(125)
    assert m.avg_loss == pytest.approx(-50)
    assert m.max_drawdown > 0
    assert m.profit_factor == pytest.approx(250 / 50)


def test_compute_metrics_empty_safe():
    m = compute_metrics([1000], [])
    assert m.total_return == 0.0
    assert m.num_trades == 0
    assert m.sharpe == 0.0
    assert m.max_drawdown == 0.0


def test_calmar_relationship():
    curve = [1000, 1200, 1000, 1500]
    m = compute_metrics(curve, [], periods_per_year=252)
    if m.max_drawdown > 0:
        assert m.calmar == pytest.approx(m.annualized_return / m.max_drawdown)
