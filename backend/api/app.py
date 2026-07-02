"""FastAPI application factory.

`create_app()` builds a fully wired app: a database, an in-process paper broker
(the default trading mode) and a risk engine. Routes are intentionally compact
and grouped in one module for clarity at this stage; they can be split into a
``routes/`` package as the surface grows.
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select

from backend import __version__
from backend.api.schemas import (
    BacktestRequest,
    BacktestResponse,
    HealthResponse,
    OrderIn,
    OrderOut,
    PortfolioOut,
    SignalIn,
    SignalOut,
)
from backend.backtesting import Backtest, Bar
from backend.database import Database, Signal, Trade
from backend.domain.enums import OrderStatus
from backend.paper_trading import ExecutionConfig, PaperBroker
from backend.portfolio import Portfolio
from backend.risk import RiskEngine, RiskLimits


class TradingSession:
    """In-process paper-trading state shared across requests.

    Holds the broker, the last seen price per symbol (so the portfolio can be
    valued without a live feed) and a monotonically increasing bar counter.
    """

    def __init__(self, broker: PaperBroker) -> None:
        self.broker = broker
        self.last_prices: dict[str, float] = {}
        self.bar_index = 0


def create_app(
    database: Database | None = None,
    *,
    initial_cash: float = 10_000.0,
    risk_limits: RiskLimits | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application.

    :param database: Database to use (a default SQLite one is created if None).
    :param initial_cash: Starting paper cash.
    :param risk_limits: Risk limits for the paper session.
    :return: A configured :class:`fastapi.FastAPI`.
    """
    db = database or Database()
    risk = RiskEngine(risk_limits or RiskLimits())
    broker = PaperBroker(Portfolio(initial_cash), ExecutionConfig(), risk_engine=risk)
    session = TradingSession(broker)

    app = FastAPI(title="AI Quant Trading Platform API", version=__version__)
    app.state.db = db
    app.state.session = session

    def get_db() -> Database:
        return app.state.db

    def get_session() -> TradingSession:
        return app.state.session

    # --- Health ---

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, mode="paper")

    # --- Signals ---

    @app.post("/signals", response_model=SignalOut, tags=["signals"], status_code=201)
    def create_signal(payload: SignalIn, db: Database = Depends(get_db)) -> SignalOut:
        with db.session_scope() as s:
            row = Signal(
                symbol=payload.symbol,
                score=payload.score,
                action=payload.action,
                reason=payload.reason,
            )
            s.add(row)
            s.flush()
            row_id = row.id
        return SignalOut(id=row_id, **payload.model_dump())

    @app.get("/signals", response_model=list[SignalOut], tags=["signals"])
    def list_signals(limit: int = 100, db: Database = Depends(get_db)) -> list[SignalOut]:
        with db.session_scope() as s:
            rows = s.execute(
                select(Signal).order_by(Signal.id.desc()).limit(limit)
            ).scalars().all()
            return [
                SignalOut(
                    id=r.id, symbol=r.symbol, score=r.score, action=r.action, reason=r.reason
                )
                for r in rows
            ]

    # --- Paper trading ---

    @app.post("/paper/orders", response_model=OrderOut, tags=["paper"], status_code=201)
    def submit_order(
        payload: OrderIn,
        sess: TradingSession = Depends(get_session),
        db: Database = Depends(get_db),
    ) -> OrderOut:
        order = sess.broker.make_order(
            payload.symbol, payload.side, payload.quantity, reason=payload.reason
        )
        sess.bar_index += 1
        sess.broker.submit(order, price=payload.price, bar_index=sess.bar_index)
        sess.last_prices[payload.symbol] = payload.price

        # Persist fills as trades.
        if order.status in (OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED):
            with db.session_scope() as s:
                for fill in order.fills:
                    s.add(
                        Trade(
                            symbol=fill.symbol,
                            side=str(fill.side),
                            quantity=fill.quantity,
                            price=fill.price,
                            fee=fill.fee,
                            order_id=order.id,
                            mode="paper",
                            strategy=order.reason,
                        )
                    )
        return _order_out(order)

    @app.get("/paper/portfolio", response_model=PortfolioOut, tags=["paper"])
    def get_portfolio(sess: TradingSession = Depends(get_session)) -> PortfolioOut:
        snap = sess.broker.portfolio.snapshot(sess.last_prices)
        return PortfolioOut(
            cash=snap["cash"],
            equity=snap["equity"],
            realized_pnl=snap["realized_pnl"],
            unrealized_pnl=snap["unrealized_pnl"],
            fees_paid=snap["fees_paid"],
            total_return=snap["total_return"],
            open_positions=snap["open_positions"],
        )

    @app.get("/paper/trades", response_model=list[OrderOut], tags=["paper"])
    def list_trades(db: Database = Depends(get_db)) -> list[dict[str, Any]]:
        with db.session_scope() as s:
            rows = s.execute(select(Trade).order_by(Trade.id.desc())).scalars().all()
            return [
                {
                    "id": str(r.id),
                    "symbol": r.symbol,
                    "side": r.side,
                    "quantity": r.quantity,
                    "status": "filled",
                    "filled_quantity": r.quantity,
                    "avg_fill_price": r.price,
                    "reject_reason": None,
                }
                for r in rows
            ]

    # --- Backtest ---

    @app.post("/backtest", response_model=BacktestResponse, tags=["backtest"])
    def run_backtest(req: BacktestRequest) -> BacktestResponse:
        if not req.bars:
            raise HTTPException(status_code=400, detail="bars must not be empty")

        bars = [
            Bar(
                timestamp=i,
                open=b.close,
                high=b.close,
                low=b.close,
                close=b.close,
                symbol=req.symbol,
                features={"action": b.action},
            )
            for i, b in enumerate(req.bars)
        ]

        from backend.domain.enums import Side as _Side

        def strategy(ctx: Any) -> Any:
            action = ctx.bar.features.get("action")
            if action == "buy" and ctx.portfolio.position_quantity(req.symbol) <= 0:
                return [ctx.broker.make_order(req.symbol, _Side.BUY, req.quantity)]
            if action == "sell" and ctx.portfolio.position_quantity(req.symbol) > 0:
                return [ctx.broker.make_order(req.symbol, _Side.SELL, req.quantity)]
            return None

        bt = Backtest(
            strategy,
            initial_cash=req.initial_cash,
            execution=ExecutionConfig(fee_rate=req.fee_rate, slippage_rate=req.slippage_rate),
        )
        result = bt.run(bars)
        return BacktestResponse(
            metrics=result.metrics.to_dict(),
            equity_curve=result.equity_curve,
            num_orders=result.num_orders,
            num_rejected=result.num_rejected,
        )

    return app


def _order_out(order: Any) -> OrderOut:
    return OrderOut(
        id=order.id,
        symbol=order.symbol,
        side=order.side,
        quantity=order.quantity,
        status=str(order.status),
        filled_quantity=order.filled_quantity,
        avg_fill_price=order.avg_fill_price,
        reject_reason=order.reject_reason,
    )
