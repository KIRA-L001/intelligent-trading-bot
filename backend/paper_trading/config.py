"""Execution modelling configuration for the paper broker."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExecutionConfig(BaseModel):
    """Parameters governing how the paper broker models fills.

    Defaults are deliberately conservative-but-realistic for crypto spot:
    10 bps taker fee and 5 bps slippage.
    """

    # Commission as a fraction of notional (0.001 == 10 bps).
    fee_rate: float = Field(default=0.001, ge=0.0, le=0.1)

    # Slippage as a fraction of price, applied adverse to the order side
    # (buys fill higher, sells fill lower).
    slippage_rate: float = Field(default=0.0005, ge=0.0, le=0.1)

    # Latency in bars between submission and fill. 0 == fill on the same bar.
    latency_bars: int = Field(default=0, ge=0)

    # Fraction of the requested quantity that fills per bar (1.0 == full fill).
    # Values < 1 model partial fills across successive bars.
    fill_ratio: float = Field(default=1.0, gt=0.0, le=1.0)

    # If True, market orders always fill (subject to fill_ratio). If False, a
    # limit order only fills when price is favourable.
    always_fill_market: bool = True
