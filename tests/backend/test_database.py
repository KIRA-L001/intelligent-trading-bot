"""Tests for the database layer (against in-memory SQLite)."""

import pytest
from sqlalchemy import select

from backend.database import Database, Experiment, RiskLog, Signal, Trade


@pytest.fixture
def db():
    # A fresh in-memory database per test.
    database = Database(url="sqlite:///:memory:")
    yield database
    database.drop_all()


def test_tables_created(db):
    # create_all ran in the constructor; inserting proves the schema exists.
    with db.session_scope() as s:
        s.add(Trade(symbol="BTCUSDT", side="buy", quantity=1, price=100))
    with db.session_scope() as s:
        count = len(s.execute(select(Trade)).scalars().all())
    assert count == 1


def test_trade_defaults(db):
    with db.session_scope() as s:
        t = Trade(symbol="ETHUSDT", side="sell", quantity=2, price=50)
        s.add(t)
    with db.session_scope() as s:
        trade = s.execute(select(Trade)).scalars().one()
        assert trade.mode == "paper"  # default mode is PAPER
        assert trade.fee == 0.0
        assert trade.timestamp is not None


def test_experiment_json_roundtrip(db):
    with db.session_scope() as s:
        s.add(
            Experiment(
                name="exp1",
                config={"lr": 0.01, "layers": [8, 4]},
                metrics={"sharpe": 1.9},
            )
        )
    with db.session_scope() as s:
        exp = s.execute(select(Experiment)).scalars().one()
        assert exp.config["layers"] == [8, 4]
        assert exp.metrics["sharpe"] == 1.9
        assert exp.status == "created"


def test_signal_and_risklog_persist(db):
    with db.session_scope() as s:
        s.add(Signal(symbol="BTCUSDT", score=0.42, action="buy", reason="ai"))
        s.add(RiskLog(symbol="BTCUSDT", allowed=False, reason="max drawdown", order_notional=500))
    with db.session_scope() as s:
        sig = s.execute(select(Signal)).scalars().one()
        rl = s.execute(select(RiskLog)).scalars().one()
        assert sig.action == "buy"
        assert rl.allowed is False
        assert rl.order_notional == 500


def test_session_scope_rolls_back_on_error(db):
    with pytest.raises(RuntimeError):
        with db.session_scope() as s:
            s.add(Trade(symbol="BTCUSDT", side="buy", quantity=1, price=100))
            raise RuntimeError("boom")
    # The failed transaction must not have persisted the row.
    with db.session_scope() as s:
        assert s.execute(select(Trade)).scalars().all() == []
