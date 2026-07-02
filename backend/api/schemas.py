"""Pydantic request/response schemas for the API."""

from __future__ import annotations

from pydantic import BaseModel, Field

from backend.domain.enums import Side


class HealthResponse(BaseModel):
    status: str
    version: str
    mode: str


class SignalIn(BaseModel):
    symbol: str
    score: float
    action: str = Field(pattern="^(buy|sell|hold)$")
    reason: str | None = None


class SignalOut(SignalIn):
    id: int


class OrderIn(BaseModel):
    symbol: str
    side: Side
    quantity: float = Field(gt=0)
    price: float = Field(gt=0)
    reason: str | None = None


class OrderOut(BaseModel):
    id: str
    symbol: str
    side: Side
    quantity: float
    status: str
    filled_quantity: float
    avg_fill_price: float
    reject_reason: str | None = None


class PortfolioOut(BaseModel):
    cash: float
    equity: float
    realized_pnl: float
    unrealized_pnl: float
    fees_paid: float
    total_return: float
    open_positions: int


class BacktestBar(BaseModel):
    close: float
    action: str | None = Field(default=None, pattern="^(buy|sell|hold)$")


class BacktestRequest(BaseModel):
    symbol: str = "ASSET"
    initial_cash: float = Field(default=10_000, gt=0)
    fee_rate: float = Field(default=0.001, ge=0)
    slippage_rate: float = Field(default=0.0005, ge=0)
    quantity: float = Field(default=1.0, gt=0)
    bars: list[BacktestBar]


class BacktestResponse(BaseModel):
    metrics: dict
    equity_curve: list[float]
    num_orders: int
    num_rejected: int
