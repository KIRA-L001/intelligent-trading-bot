"""API integration tests using FastAPI's TestClient (in-memory SQLite)."""

import pytest
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.database import Database
from backend.risk import RiskLimits


@pytest.fixture
def client():
    db = Database(url="sqlite:///:memory:")
    app = create_app(db, initial_cash=10_000, risk_limits=RiskLimits(max_position_pct=None, max_gross_exposure_pct=None))
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["mode"] == "paper"


def test_create_and_list_signals(client):
    r = client.post("/signals", json={"symbol": "BTCUSDT", "score": 0.4, "action": "buy"})
    assert r.status_code == 201
    assert r.json()["id"] >= 1

    r2 = client.get("/signals")
    assert r2.status_code == 200
    assert len(r2.json()) == 1
    assert r2.json()[0]["symbol"] == "BTCUSDT"


def test_signal_validation_rejects_bad_action(client):
    r = client.post("/signals", json={"symbol": "BTCUSDT", "score": 0.4, "action": "explode"})
    assert r.status_code == 422  # pydantic pattern validation


def test_submit_paper_order_and_portfolio(client):
    r = client.post(
        "/paper/orders",
        json={"symbol": "BTCUSDT", "side": "buy", "quantity": 1, "price": 100},
    )
    assert r.status_code == 201
    assert r.json()["status"] == "filled"

    p = client.get("/paper/portfolio").json()
    assert p["open_positions"] == 1
    # Cash reduced by notional + default fee.
    assert p["cash"] < 10_000

    trades = client.get("/paper/trades").json()
    assert len(trades) == 1
    assert trades[0]["symbol"] == "BTCUSDT"


def test_risk_rejection_returns_reject_reason():
    db = Database(url="sqlite:///:memory:")
    app = create_app(db, initial_cash=1000, risk_limits=RiskLimits(max_position_pct=0.1, max_gross_exposure_pct=None))
    with TestClient(app) as c:
        r = c.post(
            "/paper/orders",
            json={"symbol": "BTCUSDT", "side": "buy", "quantity": 100, "price": 100},
        )
        assert r.status_code == 201
        body = r.json()
        assert body["status"] == "rejected"
        assert body["reject_reason"]
        # No trade persisted.
        assert c.get("/paper/trades").json() == []


def test_backtest_endpoint():
    db = Database(url="sqlite:///:memory:")
    app = create_app(db)
    with TestClient(app) as c:
        payload = {
            "symbol": "BTCUSDT",
            "initial_cash": 1000,
            "fee_rate": 0,
            "slippage_rate": 0,
            "quantity": 1,
            "bars": [
                {"close": 100, "action": "buy"},
                {"close": 110, "action": "hold"},
                {"close": 120, "action": "sell"},
            ],
        }
        r = c.post("/backtest", json=payload)
        assert r.status_code == 200
        body = r.json()
        assert body["num_orders"] == 2
        assert "sharpe" in body["metrics"]
        assert len(body["equity_curve"]) == 3


def test_backtest_empty_bars_rejected():
    db = Database(url="sqlite:///:memory:")
    app = create_app(db)
    with TestClient(app) as c:
        r = c.post("/backtest", json={"bars": []})
        assert r.status_code == 400
