"""Tests for the event-driven backtest engine."""

import pytest

from backend.backtesting import Backtest, Bar
from backend.domain import Side
from backend.paper_trading import ExecutionConfig
from backend.risk import RiskEngine, RiskLimits


def _bars(prices, symbol="BTCUSDT"):
    return [
        Bar(timestamp=i, open=p, high=p, low=p, close=p, volume=1.0, symbol=symbol)
        for i, p in enumerate(prices)
    ]


def test_buy_and_hold_tracks_price():
    # Buy on the first bar, then hold.
    def strategy(ctx):
        if ctx.index == 0:
            return [ctx.broker.make_order("BTCUSDT", Side.BUY, 1)]
        return None

    bars = _bars([100, 110, 120, 130])
    bt = Backtest(strategy, initial_cash=1000, execution=ExecutionConfig(fee_rate=0, slippage_rate=0))
    result = bt.run(bars)

    # Bought 1 @ 100; final equity = 1000 - 100 + 130 = 1030.
    assert result.equity_curve[-1] == pytest.approx(1030)
    assert result.metrics.total_return == pytest.approx(0.03)
    assert result.num_orders == 1
    assert result.num_rejected == 0


def test_roundtrip_produces_trade_pnl():
    def strategy(ctx):
        if ctx.index == 0:
            return [ctx.broker.make_order("BTCUSDT", Side.BUY, 1)]
        if ctx.index == 2:
            return [ctx.broker.make_order("BTCUSDT", Side.SELL, 1)]
        return None

    bars = _bars([100, 110, 120])
    bt = Backtest(strategy, initial_cash=1000, execution=ExecutionConfig(fee_rate=0, slippage_rate=0))
    result = bt.run(bars)

    # Closed 1 @ (120-100) = +20.
    assert result.trade_pnls == [pytest.approx(20)]
    assert result.metrics.num_trades == 1
    assert result.metrics.win_rate == 1.0


def test_risk_engine_rejections_counted():
    def strategy(ctx):
        if ctx.index == 0:
            # Way over the position cap.
            return [ctx.broker.make_order("BTCUSDT", Side.BUY, 100)]
        return None

    risk = RiskEngine(RiskLimits(max_position_pct=0.1, max_gross_exposure_pct=None))
    bars = _bars([100, 110])
    bt = Backtest(strategy, initial_cash=1000, risk_engine=risk)
    result = bt.run(bars)

    assert result.num_rejected == 1
    assert result.final_portfolio["open_positions"] == 0


def test_empty_bars_is_safe():
    bt = Backtest(lambda ctx: None)
    result = bt.run([])
    assert result.equity_curve == []
    assert result.metrics.num_trades == 0


def test_result_is_serializable():
    def strategy(ctx):
        if ctx.index == 0:
            return [ctx.broker.make_order("BTCUSDT", Side.BUY, 1)]
        return None

    bars = _bars([100, 105])
    result = Backtest(strategy, initial_cash=1000).run(bars)
    d = result.to_dict()
    assert "metrics" in d and "equity_curve" in d
    assert isinstance(d["timestamps"][0], str)
