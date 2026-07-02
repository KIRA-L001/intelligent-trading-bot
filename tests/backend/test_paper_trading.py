"""Tests for the paper broker."""

import pytest

from backend.domain import OrderStatus, OrderType, Side
from backend.paper_trading import ExecutionConfig, PaperBroker
from backend.portfolio import Portfolio
from backend.risk import RiskEngine, RiskLimits


def test_default_is_paper_mode():
    broker = PaperBroker()
    assert broker.is_paper is True


def test_market_order_fills_immediately_zero_latency():
    broker = PaperBroker(
        Portfolio(10_000),
        ExecutionConfig(fee_rate=0.0, slippage_rate=0.0),
    )
    order = broker.make_order("BTCUSDT", Side.BUY, 2)
    broker.submit(order, price=100, bar_index=0)
    assert order.status is OrderStatus.FILLED
    assert broker.portfolio.position_quantity("BTCUSDT") == 2
    assert broker.portfolio.cash == pytest.approx(10_000 - 200)


def test_slippage_moves_price_adverse():
    broker = PaperBroker(Portfolio(10_000), ExecutionConfig(fee_rate=0.0, slippage_rate=0.01))
    order = broker.make_order("BTCUSDT", Side.BUY, 1)
    broker.submit(order, price=100, bar_index=0)
    # Buy slips up by 1% -> 101.
    assert order.avg_fill_price == pytest.approx(101)

    sell = broker.make_order("BTCUSDT", Side.SELL, 1)
    broker.submit(sell, price=100, bar_index=1)
    # Sell slips down by 1% -> 99.
    assert sell.avg_fill_price == pytest.approx(99)


def test_fees_charged():
    broker = PaperBroker(Portfolio(10_000), ExecutionConfig(fee_rate=0.001, slippage_rate=0.0))
    order = broker.make_order("BTCUSDT", Side.BUY, 10)
    broker.submit(order, price=100, bar_index=0)
    # Notional 1,000; fee 0.1% = 1.
    assert order.total_fees == pytest.approx(1.0)
    assert broker.portfolio.cash == pytest.approx(10_000 - 1000 - 1)


def test_latency_delays_fill():
    broker = PaperBroker(
        Portfolio(10_000),
        ExecutionConfig(fee_rate=0.0, slippage_rate=0.0, latency_bars=2),
    )
    order = broker.make_order("BTCUSDT", Side.BUY, 1)
    broker.submit(order, price=100, bar_index=0)
    assert order.status is OrderStatus.PENDING  # not yet eligible
    broker.on_bar(price=100, bar_index=1)
    assert order.status is OrderStatus.PENDING
    broker.on_bar(price=100, bar_index=2)  # eligible now
    assert order.status is OrderStatus.FILLED


def test_partial_fills_across_bars():
    broker = PaperBroker(
        Portfolio(100_000),
        ExecutionConfig(fee_rate=0.0, slippage_rate=0.0, fill_ratio=0.5),
    )
    order = broker.make_order("BTCUSDT", Side.BUY, 8)
    # Slice size is a fixed fraction of the ORIGINAL quantity (8 * 0.5 = 4),
    # so the order completes in exactly 1/fill_ratio = 2 bars.
    broker.submit(order, price=100, bar_index=0)  # fills 4
    assert order.filled_quantity == pytest.approx(4)
    assert order.status is OrderStatus.PARTIALLY_FILLED
    broker.on_bar(price=100, bar_index=1)  # fills remaining 4
    assert order.filled_quantity == pytest.approx(8)
    assert order.status is OrderStatus.FILLED


def test_limit_order_only_fills_when_favourable():
    broker = PaperBroker(Portfolio(10_000), ExecutionConfig(fee_rate=0.0, slippage_rate=0.0))
    order = broker.make_order("BTCUSDT", Side.BUY, 1, type=OrderType.LIMIT, limit_price=95)
    broker.submit(order, price=100, bar_index=0)  # price 100 > limit 95, no fill
    assert order.status is OrderStatus.PENDING
    broker.on_bar(price=94, bar_index=1)  # price 94 <= limit -> fill at limit 95
    assert order.status is OrderStatus.FILLED
    assert order.avg_fill_price == pytest.approx(95)


def test_risk_gate_rejects_order():
    risk = RiskEngine(RiskLimits(max_position_pct=0.1, max_gross_exposure_pct=None))
    broker = PaperBroker(Portfolio(10_000), ExecutionConfig(), risk_engine=risk)
    # 20 @ 100 = 2,000 = 20% > 10% cap.
    order = broker.make_order("BTCUSDT", Side.BUY, 20)
    broker.submit(order, price=100, bar_index=0)
    assert order.status is OrderStatus.REJECTED
    assert broker.portfolio.position_quantity("BTCUSDT") == 0.0


def test_journal_and_stats():
    broker = PaperBroker(Portfolio(10_000), ExecutionConfig(fee_rate=0.0, slippage_rate=0.0))
    broker.submit(broker.make_order("BTCUSDT", Side.BUY, 2), price=100, bar_index=0)
    broker.submit(broker.make_order("BTCUSDT", Side.SELL, 1), price=110, bar_index=1)
    stats = broker.stats({"BTCUSDT": 110})
    assert stats["num_fills"] == 2
    assert stats["num_buys"] == 1
    assert stats["num_sells"] == 1
    assert stats["realized_pnl"] == pytest.approx(10)  # sold 1 @ +10
    assert len(broker.journal) == 2
