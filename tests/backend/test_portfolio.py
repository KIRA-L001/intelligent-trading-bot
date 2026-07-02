"""Tests for the Portfolio accounting."""

import pytest

from backend.domain import Fill, Side
from backend.portfolio import Portfolio


def _fill(symbol, side, qty, price, fee=0.0):
    return Fill("x", symbol, side, quantity=qty, price=price, fee=fee)


def test_initial_state():
    p = Portfolio(initial_cash=10_000)
    assert p.cash == 10_000
    assert p.equity({}) == 10_000
    assert p.open_position_count == 0
    assert p.total_return({}) == 0.0


def test_negative_initial_cash_rejected():
    with pytest.raises(ValueError):
        Portfolio(initial_cash=-1)


def test_buy_reduces_cash_and_opens_position():
    p = Portfolio(initial_cash=10_000)
    p.apply_fill(_fill("BTCUSDT", Side.BUY, 2, 100, fee=1))
    assert p.cash == pytest.approx(10_000 - 201)
    assert p.position_quantity("BTCUSDT") == 2
    # Equity unchanged except the fee (marked at entry price).
    assert p.equity({"BTCUSDT": 100}) == pytest.approx(10_000 - 1)


def test_equity_tracks_price_moves():
    p = Portfolio(initial_cash=10_000)
    p.apply_fill(_fill("BTCUSDT", Side.BUY, 2, 100))
    assert p.equity({"BTCUSDT": 150}) == pytest.approx(10_000 + 100)  # +50*2
    assert p.unrealized_pnl({"BTCUSDT": 150}) == pytest.approx(100)
    assert p.total_return({"BTCUSDT": 150}) == pytest.approx(0.01)


def test_realized_pnl_on_close():
    p = Portfolio(initial_cash=10_000)
    p.apply_fill(_fill("BTCUSDT", Side.BUY, 2, 100))
    realized = p.apply_fill(_fill("BTCUSDT", Side.SELL, 2, 120))
    assert realized == pytest.approx(40)
    assert p.realized_pnl == pytest.approx(40)
    # All cash again, plus the 40 profit.
    assert p.cash == pytest.approx(10_040)
    assert p.equity({"BTCUSDT": 120}) == pytest.approx(10_040)


def test_short_position_cash_and_equity():
    p = Portfolio(initial_cash=10_000)
    p.apply_fill(_fill("BTCUSDT", Side.SELL, 2, 100))  # open short, receive cash
    assert p.cash == pytest.approx(10_200)
    assert p.position_quantity("BTCUSDT") == -2
    # Marked at entry: equity unchanged.
    assert p.equity({"BTCUSDT": 100}) == pytest.approx(10_000)
    # Price falls -> short profit.
    assert p.equity({"BTCUSDT": 80}) == pytest.approx(10_040)


def test_exposure_metrics():
    p = Portfolio(initial_cash=10_000)
    p.apply_fill(_fill("BTCUSDT", Side.BUY, 10, 100))  # +1000 long
    p.apply_fill(_fill("ETHUSDT", Side.SELL, 5, 100))  # -500 short
    prices = {"BTCUSDT": 100, "ETHUSDT": 100}
    assert p.gross_exposure(prices) == pytest.approx(1500)
    assert p.net_exposure(prices) == pytest.approx(500)
    assert p.open_position_count == 2
    # Gross exposure relative to equity (~10,000).
    assert p.gross_exposure_pct(prices) == pytest.approx(0.15, abs=1e-3)


def test_snapshot_structure():
    p = Portfolio(initial_cash=10_000)
    p.apply_fill(_fill("BTCUSDT", Side.BUY, 1, 100, fee=1))
    snap = p.snapshot({"BTCUSDT": 110})
    assert snap["cash"] == pytest.approx(10_000 - 101)
    assert snap["open_positions"] == 1
    assert "BTCUSDT" in snap["positions"]
    assert snap["fees_paid"] == pytest.approx(1)
    assert snap["unrealized_pnl"] == pytest.approx(10)
