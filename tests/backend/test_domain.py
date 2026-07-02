"""Tests for the trading domain value objects."""

import pytest

from backend.domain import Fill, Order, OrderStatus, OrderType, Position, Side

# --- Enums ---


def test_side_sign_and_opposite():
    assert Side.BUY.sign == 1
    assert Side.SELL.sign == -1
    assert Side.BUY.opposite() is Side.SELL
    assert Side.SELL.opposite() is Side.BUY


def test_order_status_flags():
    assert OrderStatus.FILLED.is_terminal
    assert not OrderStatus.PENDING.is_terminal
    assert OrderStatus.PARTIALLY_FILLED.is_active
    assert not OrderStatus.CANCELED.is_active


# --- Fill ---


def test_fill_cash_flow_buy_and_sell():
    buy = Fill("o1", "BTCUSDT", Side.BUY, quantity=2, price=100, fee=1)
    # Buying spends: -(2*100) - 1 = -201
    assert buy.cash_flow == pytest.approx(-201)
    assert buy.notional == 200

    sell = Fill("o2", "BTCUSDT", Side.SELL, quantity=2, price=100, fee=1)
    # Selling receives: +(2*100) - 1 = 199
    assert sell.cash_flow == pytest.approx(199)


# --- Order ---


def test_order_requires_positive_quantity():
    with pytest.raises(ValueError):
        Order("o", "BTCUSDT", Side.BUY, quantity=0)


def test_limit_order_requires_price():
    with pytest.raises(ValueError):
        Order("o", "BTCUSDT", Side.BUY, quantity=1, type=OrderType.LIMIT)


def test_order_partial_then_full_fill():
    o = Order("o", "BTCUSDT", Side.BUY, quantity=10)
    o.apply_fill(Fill("o", "BTCUSDT", Side.BUY, quantity=4, price=100, fee=0.4))
    assert o.status is OrderStatus.PARTIALLY_FILLED
    assert o.remaining_quantity == 6
    assert o.avg_fill_price == pytest.approx(100)

    o.apply_fill(Fill("o", "BTCUSDT", Side.BUY, quantity=6, price=110, fee=0.6))
    assert o.status is OrderStatus.FILLED
    assert o.filled_quantity == 10
    # VWAP of 4@100 and 6@110 = (400 + 660)/10 = 106
    assert o.avg_fill_price == pytest.approx(106)
    assert o.total_fees == pytest.approx(1.0)


def test_order_overfill_rejected():
    o = Order("o", "BTCUSDT", Side.BUY, quantity=5)
    with pytest.raises(ValueError):
        o.apply_fill(Fill("o", "BTCUSDT", Side.BUY, quantity=6, price=100))


def test_order_reject_and_cancel():
    o = Order("o", "BTCUSDT", Side.BUY, quantity=5)
    o.reject("insufficient funds")
    assert o.status is OrderStatus.REJECTED
    assert o.reject_reason == "insufficient funds"

    o2 = Order("o2", "BTCUSDT", Side.BUY, quantity=5)
    o2.cancel()
    assert o2.status is OrderStatus.CANCELED


# --- Position ---


def _fill(side, qty, price, fee=0.0):
    return Fill("x", "BTCUSDT", side, quantity=qty, price=price, fee=fee)


def test_position_open_long():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.BUY, 2, 100))
    assert p.quantity == 2
    assert p.avg_entry_price == 100
    assert p.is_long


def test_position_increase_averages_entry():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.BUY, 2, 100))
    p.apply_fill(_fill(Side.BUY, 2, 200))
    assert p.quantity == 4
    assert p.avg_entry_price == pytest.approx(150)


def test_position_partial_close_realizes_pnl():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.BUY, 4, 100))
    realized = p.apply_fill(_fill(Side.SELL, 1, 120))
    # Closed 1 @ profit (120-100) = 20
    assert realized == pytest.approx(20)
    assert p.realized_pnl == pytest.approx(20)
    assert p.quantity == 3
    assert p.avg_entry_price == pytest.approx(100)  # unchanged for remainder


def test_position_full_close():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.BUY, 4, 100))
    p.apply_fill(_fill(Side.SELL, 4, 90))
    assert p.is_flat
    assert p.realized_pnl == pytest.approx(-40)  # loss of 10 * 4
    assert p.avg_entry_price == 0.0


def test_position_flip_long_to_short():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.BUY, 2, 100))
    realized = p.apply_fill(_fill(Side.SELL, 5, 120))
    # Close 2 @ +20 each = +40 realized; open 3 short at 120.
    assert realized == pytest.approx(40)
    assert p.quantity == pytest.approx(-3)
    assert p.avg_entry_price == pytest.approx(120)
    assert p.is_short


def test_position_short_pnl_and_unrealized():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.SELL, 2, 100))  # open short
    assert p.is_short
    # Price falls to 80 -> short profit (100-80)*2 = 40
    assert p.unrealized_pnl(80) == pytest.approx(40)
    # Price rises to 110 -> short loss (100-110)*2 = -20 (signed: qty -2)
    assert p.unrealized_pnl(110) == pytest.approx(-20)
    assert p.market_value(110) == pytest.approx(-220)


def test_position_fees_tracked_in_net_realized():
    p = Position("BTCUSDT")
    p.apply_fill(_fill(Side.BUY, 2, 100, fee=1))
    p.apply_fill(_fill(Side.SELL, 2, 110, fee=1))
    assert p.realized_pnl == pytest.approx(20)  # gross
    assert p.fees_paid == pytest.approx(2)
    assert p.net_realized_pnl == pytest.approx(18)
