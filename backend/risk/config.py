"""Risk limit configuration.

A pydantic model so limits can be loaded straight from the platform config file
and validated (e.g. fractions must be within sensible bounds). Every limit is
optional; ``None`` means "do not enforce this particular check", which keeps the
engine usable with only the limits a given strategy cares about.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class RiskLimits(BaseModel):
    """Configurable risk limits enforced by the :class:`RiskEngine`.

    Fractions are expressed as decimals (``0.02`` == 2%). Loss limits are
    positive magnitudes (a ``daily_loss_limit`` of ``0.05`` blocks trading once
    the day's loss reaches 5% of the reference equity).
    """

    # --- Position sizing ---
    risk_per_trade: float = Field(default=0.02, ge=0.0, le=1.0)
    max_position_pct: float | None = Field(default=0.25, ge=0.0, le=10.0)

    # --- Portfolio exposure ---
    max_gross_exposure_pct: float | None = Field(default=1.0, ge=0.0, le=100.0)
    max_open_trades: int | None = Field(default=None, ge=0)

    # --- Loss limits (fractions of reference equity) ---
    max_drawdown_pct: float | None = Field(default=0.25, ge=0.0, le=1.0)
    daily_loss_limit: float | None = Field(default=None, ge=0.0, le=1.0)
    weekly_loss_limit: float | None = Field(default=None, ge=0.0, le=1.0)
    monthly_loss_limit: float | None = Field(default=None, ge=0.0, le=1.0)

    # --- Trade cadence ---
    cooldown_bars: int = Field(default=0, ge=0)

    # --- Stops (informational defaults consumed by execution/paper trading) ---
    atr_stop_multiplier: float | None = Field(default=None, ge=0.0)
    trailing_stop_pct: float | None = Field(default=None, ge=0.0, le=1.0)

    # --- Minimum order size (below this, orders are rejected as dust) ---
    min_order_notional: float = Field(default=0.0, ge=0.0)
