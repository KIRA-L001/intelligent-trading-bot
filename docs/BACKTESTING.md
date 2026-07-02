# Backtesting Engine

`backend/backtesting/` is a professional, event-driven backtester (STEP 11). It
**reuses the execution stack** — a backtest drives a real
[`PaperBroker`](PAPER_TRADING.md) with the same fees/slippage/latency/partial-fill
model and the same [`RiskEngine`](RISK_ENGINE.md) gate — so simulated results are
consistent with paper trading by construction.

The engine and metrics are pure Python (no pandas/numpy needed), so the whole
module runs and is unit-tested in a minimal environment.

## Event loop — `Backtest`

```python
from backend.backtesting import Backtest, Bar
from backend.paper_trading import ExecutionConfig
from backend.risk import RiskEngine, RiskLimits
from backend.domain import Side

def strategy(ctx):
    # ctx exposes: ctx.bar, ctx.index, ctx.broker, ctx.portfolio
    if ctx.bar.features.get("signal") == "buy":
        return [ctx.broker.make_order(ctx.bar.symbol, Side.BUY, 1)]
    return None

bt = Backtest(
    strategy,
    initial_cash=10_000,
    execution=ExecutionConfig(fee_rate=0.001, slippage_rate=0.0005, latency_bars=1),
    risk_engine=RiskEngine(RiskLimits(max_position_pct=0.2)),
    periods_per_year=252,
)
result = bt.run(bars)          # bars: Sequence[Bar]
print(result.metrics.to_dict())
```

At each bar the engine (1) progresses pending fills, (2) calls the strategy,
(3) submits returned orders through the risk-gated broker, (4) records equity.
The strategy is any callable — an ML pipeline, a rule, or a plugin strategy.

`Bar` carries OHLCV plus an optional `features` dict, so predictions/indicators
computed by the existing pipeline can be attached per bar and read by the
strategy.

## Metrics — `compute_metrics`

Computed from the equity curve and per-trade PnLs:

Sharpe · Sortino · Calmar · annualized return · volatility · **max drawdown**
(+ duration) · win rate · profit factor · expectancy · avg win/loss · best/worst
trade. Annualization uses `periods_per_year` so the same code serves 1-min,
hourly or daily bars.

## Walk-forward — `walk_forward`

Out-of-sample validation over consecutive `(train, test)` windows (mirrors the
legacy `predict_rolling` idea at the backtest level):

```python
from backend.backtesting.walkforward import walk_forward

res = walk_forward(
    bars, strategy,
    train_size=2000, test_size=500,
    anchored=False,                     # rolling window (True = expanding)
    on_train=lambda train_bars, fold: refit_model(train_bars),  # optional re-fit
    risk_engine_factory=lambda: RiskEngine(RiskLimits()),       # fresh per fold
)
res.combined_metrics   # metrics stitched across all OOS folds
```

`on_train` is where a caller re-fits an ML model for each fold; the engine then
backtests only the unseen test window, so results are genuinely out-of-sample.

## Monte-Carlo — `monte_carlo`

Bootstraps the trade sequence (resample with replacement, seeded/reproducible) to
turn a single backtest into a distribution:

```python
from backend.backtesting.walkforward import monte_carlo
mc = monte_carlo(result.trade_pnls, num_simulations=1000, seed=42)
mc.pnl_p05, mc.pnl_p95, mc.max_drawdown_p95, mc.prob_profit
```

## HTML report — `render_html_report` / `write_html_report`

Produces a **standalone** HTML file (no external CSS/JS, inline SVG equity curve,
title HTML-escaped) — safe to archive or attach to a notification:

```python
from backend.backtesting.report import write_html_report
write_html_report(result, "reports/backtest.html", title="BTCUSDT 1h")
```

## Design note

The legacy `common/backtesting.py` was a single-pass alternating buy/sell loop
with no fees, sizing, or risk metrics. This engine supersedes it while reusing
the portfolio/risk/paper-trading modules; the legacy function remains for
backward compatibility until callers migrate.
