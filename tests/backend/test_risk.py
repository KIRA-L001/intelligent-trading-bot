"""Tests for the risk engine."""

import pytest

from backend.domain import Fill, Order, Side
from backend.portfolio import Portfolio
from backend.risk import RiskEngine, RiskLimits


def _order(symbol, side, qty):
    return Order("o", symbol, side, quantity=qty)


def _buy_fill(symbol, qty, price):
    return Fill("x", symbol, Side.BUY, quantity=qty, price=price)


# --- Sizing ---


def test_size_order_with_stop_is_fixed_fractional():
    eng = RiskEngine(RiskLimits(risk_per_trade=0.01, max_position_pct=None))
    # Risk 1% of 10,000 = 100; stop distance 10 -> 10 units.
    qty = eng.size_order(equity=10_000, entry_price=100, stop_price=90)
    assert qty == pytest.approx(10)


def test_size_order_without_stop_uses_notional_cap():
    eng = RiskEngine(RiskLimits(max_position_pct=0.25))
    # 25% of 10,000 = 2,500 notional / price 100 = 25 units.
    qty = eng.size_order(equity=10_000, entry_price=100)
    assert qty == pytest.approx(25)


def test_size_order_capped_by_max_position_pct():
    eng = RiskEngine(RiskLimits(risk_per_trade=0.5, max_position_pct=0.1))
    # Risk sizing would be huge, but cap is 10% of 10,000 / 100 = 10 units.
    qty = eng.size_order(equity=10_000, entry_price=100, stop_price=99)
    assert qty == pytest.approx(10)


def test_size_order_zero_on_bad_inputs():
    eng = RiskEngine()
    assert eng.size_order(equity=0, entry_price=100) == 0.0
    assert eng.size_order(equity=10_000, entry_price=0) == 0.0


# --- Checks ---


def test_order_allowed_by_default():
    eng = RiskEngine(RiskLimits())
    p = Portfolio(10_000)
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 1), p, {"BTCUSDT": 100})
    assert decision.allowed
    assert bool(decision) is True


def test_missing_price_denied():
    eng = RiskEngine()
    p = Portfolio(10_000)
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 1), p, {})
    assert not decision.allowed


def test_min_notional_rejects_dust():
    eng = RiskEngine(RiskLimits(min_order_notional=50))
    p = Portfolio(10_000)
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 0.1), p, {"BTCUSDT": 100})
    assert not decision.allowed
    assert "min_notional" in decision.checks


def test_max_position_pct_enforced():
    eng = RiskEngine(RiskLimits(max_position_pct=0.1, max_gross_exposure_pct=None))
    p = Portfolio(10_000)
    # 20 units @ 100 = 2,000 notional = 20% > 10% cap.
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 20), p, {"BTCUSDT": 100})
    assert not decision.allowed
    assert decision.checks["max_position"] is False


def test_gross_exposure_enforced():
    eng = RiskEngine(RiskLimits(max_position_pct=None, max_gross_exposure_pct=0.5))
    p = Portfolio(10_000)
    p.apply_fill(_buy_fill("ETHUSDT", 40, 100))  # 4,000 existing exposure
    prices = {"BTCUSDT": 100, "ETHUSDT": 100}
    # Adding 20 @ 100 = 2,000 -> total 6,000 > 50% of ~10,000.
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 20), p, prices)
    assert not decision.allowed
    assert decision.checks["gross_exposure"] is False


def test_max_open_trades_enforced():
    eng = RiskEngine(
        RiskLimits(max_open_trades=1, max_position_pct=None, max_gross_exposure_pct=None)
    )
    p = Portfolio(10_000)
    p.apply_fill(_buy_fill("ETHUSDT", 1, 100))  # one open position
    prices = {"BTCUSDT": 100, "ETHUSDT": 100}
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 1), p, prices)
    assert not decision.allowed
    # But adding to the existing symbol is allowed.
    ok = eng.check_order(_order("ETHUSDT", Side.BUY, 1), p, prices)
    assert ok.allowed


def test_cooldown_enforced():
    eng = RiskEngine(
        RiskLimits(cooldown_bars=5, max_position_pct=None, max_gross_exposure_pct=None)
    )
    p = Portfolio(10_000)
    eng.record_trade("BTCUSDT", bar_index=100)
    denied = eng.check_order(_order("BTCUSDT", Side.BUY, 1), p, {"BTCUSDT": 100}, bar_index=103)
    assert not denied.allowed
    allowed = eng.check_order(_order("BTCUSDT", Side.BUY, 1), p, {"BTCUSDT": 100}, bar_index=106)
    assert allowed.allowed


def test_drawdown_trips_kill_switch():
    eng = RiskEngine(RiskLimits(max_drawdown_pct=0.2))
    p = Portfolio(7_000)  # equity 7,000 vs HWM 10,000 -> 30% drawdown
    decision = eng.check_order(
        _order("BTCUSDT", Side.BUY, 1), p, {"BTCUSDT": 100}, equity_high_water_mark=10_000
    )
    assert not decision.allowed
    assert eng.kill_switch_active
    # All further orders denied until reset.
    again = eng.check_order(_order("ETHUSDT", Side.BUY, 1), p, {"ETHUSDT": 100})
    assert not again.allowed
    eng.reset_kill_switch()
    assert not eng.kill_switch_active


def test_daily_loss_limit():
    eng = RiskEngine(
        RiskLimits(daily_loss_limit=0.05, max_position_pct=None, max_gross_exposure_pct=None)
    )
    p = Portfolio(9_000)  # down from 10,000 start of day = 10% loss
    decision = eng.check_order(
        _order("BTCUSDT", Side.BUY, 1),
        p,
        {"BTCUSDT": 100},
        period_start_equity={"day": 10_000},
    )
    assert not decision.allowed
    assert decision.checks["day_loss"] is False


def test_manual_kill_switch():
    eng = RiskEngine()
    eng.trip_kill_switch("manual stop")
    p = Portfolio(10_000)
    decision = eng.check_order(_order("BTCUSDT", Side.BUY, 1), p, {"BTCUSDT": 100})
    assert not decision.allowed
    assert "kill switch" in decision.reason
