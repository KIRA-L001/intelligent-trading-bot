"""Professional backtesting engine (STEP 11).

Composes on the existing execution stack: a backtest drives a
:class:`~backend.paper_trading.PaperBroker` (with the same fees/slippage/latency
model and optional :class:`~backend.risk.RiskEngine`) bar-by-bar over historical
data, records the equity curve, and computes a full set of performance metrics.

The metrics module is pure Python (no pandas/numpy required) so it is testable in
any environment; the engine accepts plain sequences of bars.
"""

from backend.backtesting.engine import Backtest, BacktestResult, Bar
from backend.backtesting.metrics import PerformanceMetrics, compute_metrics

__all__ = [
    "PerformanceMetrics",
    "compute_metrics",
    "Backtest",
    "BacktestResult",
    "Bar",
]
