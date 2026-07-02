"""Realistic paper-trading engine (the default trading mode).

Simulates order execution with configurable fees, slippage, latency and partial
fills against a :class:`~backend.portfolio.Portfolio`, optionally gated by a
:class:`~backend.risk.RiskEngine`. Keeps a trade journal and computes summary
statistics.
"""

from backend.paper_trading.broker import PaperBroker
from backend.paper_trading.config import ExecutionConfig

__all__ = ["PaperBroker", "ExecutionConfig"]
