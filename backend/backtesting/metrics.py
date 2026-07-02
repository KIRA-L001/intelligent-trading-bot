"""Performance metrics for backtests (pure Python, no numpy/pandas).

All metrics are computed from an *equity curve* (a sequence of account values,
one per bar) and/or a list of per-trade PnLs. Ratios that annualize take a
``periods_per_year`` argument so the same code works for 1-minute, hourly or
daily bars.

Definitions follow standard quant conventions:

* **Sharpe** = mean(excess period return) / std(period return) * sqrt(P)
* **Sortino** = mean(excess period return) / downside-deviation * sqrt(P)
* **Calmar** = annualized return / max drawdown
* **Max drawdown** = largest peak-to-trough decline of the equity curve
* **Profit factor** = gross profit / gross loss
* **Expectancy** = mean PnL per trade
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass


@dataclass
class PerformanceMetrics:
    """Container for the computed performance statistics."""

    total_return: float = 0.0
    annualized_return: float = 0.0
    volatility: float = 0.0
    sharpe: float = 0.0
    sortino: float = 0.0
    calmar: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_duration: int = 0
    num_trades: int = 0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0

    def to_dict(self) -> dict[str, float]:
        """Return the metrics as a plain dict."""
        return asdict(self)


def _returns(equity_curve: list[float]) -> list[float]:
    """Simple period returns from an equity curve."""
    out: list[float] = []
    for prev, cur in zip(equity_curve, equity_curve[1:], strict=False):
        if prev != 0:
            out.append((cur - prev) / prev)
        else:
            out.append(0.0)
    return out


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _std(values: list[float], *, sample: bool = True) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mu = _mean(values)
    var = sum((v - mu) ** 2 for v in values) / (n - 1 if sample else n)
    return math.sqrt(var)


def max_drawdown(equity_curve: list[float]) -> tuple[float, int]:
    """Return ``(max_drawdown_fraction, longest_drawdown_duration_in_bars)``.

    The drawdown fraction is a positive number (0.2 == a 20% decline).
    """
    if not equity_curve:
        return 0.0, 0
    peak = equity_curve[0]
    max_dd = 0.0
    cur_duration = 0
    max_duration = 0
    for value in equity_curve:
        if value >= peak:
            # At or above the prior peak: not underwater, reset the counter.
            peak = value
            cur_duration = 0
        else:
            cur_duration += 1
            max_duration = max(max_duration, cur_duration)
        if peak > 0:
            dd = (peak - value) / peak
            max_dd = max(max_dd, dd)
    return max_dd, max_duration


def sharpe_ratio(
    returns: list[float],
    *,
    risk_free_rate: float = 0.0,
    periods_per_year: int = 252,
) -> float:
    """Annualized Sharpe ratio from per-period returns.

    :param returns: Per-period (per-bar) returns.
    :param risk_free_rate: Per-period risk-free rate (default 0).
    :param periods_per_year: Bars per year, for annualization.
    """
    if len(returns) < 2:
        return 0.0
    excess = [r - risk_free_rate for r in returns]
    sd = _std(returns)
    if sd == 0:
        return 0.0
    return (_mean(excess) / sd) * math.sqrt(periods_per_year)


def sortino_ratio(
    returns: list[float],
    *,
    risk_free_rate: float = 0.0,
    periods_per_year: int = 252,
) -> float:
    """Annualized Sortino ratio (downside-deviation denominator)."""
    if len(returns) < 2:
        return 0.0
    excess = [r - risk_free_rate for r in returns]
    downside = [min(0.0, r - risk_free_rate) for r in returns]
    dd = math.sqrt(sum(d**2 for d in downside) / len(returns))
    if dd == 0:
        return 0.0
    return (_mean(excess) / dd) * math.sqrt(periods_per_year)


def profit_factor(trade_pnls: list[float]) -> float:
    """Gross profit / gross loss. inf if there are no losing trades."""
    gross_profit = sum(p for p in trade_pnls if p > 0)
    gross_loss = -sum(p for p in trade_pnls if p < 0)
    if gross_loss == 0:
        return math.inf if gross_profit > 0 else 0.0
    return gross_profit / gross_loss


def compute_metrics(
    equity_curve: list[float],
    trade_pnls: list[float] | None = None,
    *,
    periods_per_year: int = 252,
    risk_free_rate: float = 0.0,
) -> PerformanceMetrics:
    """Compute the full metrics set from an equity curve and trade PnLs.

    :param equity_curve: Account equity sampled once per bar (len >= 1).
    :param trade_pnls: Realized PnL per closed trade (optional).
    :param periods_per_year: Bars per year for annualization.
    :param risk_free_rate: Per-period risk-free rate.
    :return: A populated :class:`PerformanceMetrics`.
    """
    m = PerformanceMetrics()
    trade_pnls = trade_pnls or []

    if len(equity_curve) >= 2 and equity_curve[0] != 0:
        m.total_return = (equity_curve[-1] - equity_curve[0]) / equity_curve[0]
        rets = _returns(equity_curve)
        m.volatility = _std(rets) * math.sqrt(periods_per_year)
        m.sharpe = sharpe_ratio(
            rets, risk_free_rate=risk_free_rate, periods_per_year=periods_per_year
        )
        m.sortino = sortino_ratio(
            rets, risk_free_rate=risk_free_rate, periods_per_year=periods_per_year
        )
        n_periods = len(rets)
        if n_periods > 0:
            growth = equity_curve[-1] / equity_curve[0]
            if growth > 0:
                m.annualized_return = growth ** (periods_per_year / n_periods) - 1

    m.max_drawdown, m.max_drawdown_duration = max_drawdown(equity_curve)
    if m.max_drawdown > 0:
        m.calmar = m.annualized_return / m.max_drawdown

    if trade_pnls:
        wins = [p for p in trade_pnls if p > 0]
        losses = [p for p in trade_pnls if p < 0]
        m.num_trades = len(trade_pnls)
        m.win_rate = len(wins) / len(trade_pnls)
        m.profit_factor = profit_factor(trade_pnls)
        m.expectancy = _mean(trade_pnls)
        m.avg_win = _mean(wins)
        m.avg_loss = _mean(losses)
        m.best_trade = max(trade_pnls)
        m.worst_trade = min(trade_pnls)

    return m
