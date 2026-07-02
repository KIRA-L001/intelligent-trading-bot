# Risk Engine

`backend/risk/` implements professional pre-trade risk management (STEP 9). It is
a **pure decision layer**: it never mutates the portfolio and never reads a clock
or market feed — every input (portfolio, prices, bar index, high-water mark) is
passed explicitly, so every decision is deterministic and unit-tested.

**Every order must pass the risk engine before it can execute.** The
`PaperBroker` wires this in automatically when a `RiskEngine` is supplied.

## Configuration — `RiskLimits`

A pydantic model (loadable straight from the platform config). Every limit is
optional; `None` disables that particular check.

| Field | Meaning | Default |
|---|---|---|
| `risk_per_trade` | Fraction of equity risked per trade (fixed-fractional sizing) | `0.02` |
| `max_position_pct` | Max single-position notional as a fraction of equity | `0.25` |
| `max_gross_exposure_pct` | Max gross exposure (Σ\|position\|) / equity | `1.0` |
| `max_open_trades` | Max number of simultaneously open symbols | `None` |
| `max_drawdown_pct` | Drawdown from equity high-water mark that trips the kill switch | `0.25` |
| `daily/weekly/monthly_loss_limit` | Loss vs. period-start equity that blocks trading | `None` |
| `cooldown_bars` | Minimum bars between trades in a symbol | `0` |
| `atr_stop_multiplier`, `trailing_stop_pct` | Stop defaults consumed by execution | `None` |
| `min_order_notional` | Reject orders below this notional (dust) | `0.0` |

## Position sizing — `RiskEngine.size_order`

```python
eng = RiskEngine(RiskLimits(risk_per_trade=0.01))
qty = eng.size_order(equity=10_000, entry_price=100, stop_price=90)  # -> 10 units
```

* **With a stop:** fixed-fractional — `qty = equity * risk_per_trade / |entry - stop|`.
* **Without a stop:** notional cap — `qty = equity * max_position_pct / entry`.
* The result is always additionally capped by `max_position_pct`.

## Pre-trade checks — `RiskEngine.check_order`

Runs, in order (short-circuiting on the first breach), and returns a
`RiskDecision(allowed, reason, checks)`:

1. **Kill switch** — if engaged, deny everything.
2. **Valid price** present for the symbol.
3. **Minimum notional** — reject dust.
4. **Max position** — projected position notional ≤ cap.
5. **Gross exposure** — projected total exposure ≤ cap.
6. **Max open trades** — only blocks *opening a new* symbol.
7. **Cooldown** — enough bars since the last trade in the symbol.
8. **Max drawdown** — vs. the supplied high-water mark; **trips the kill switch**.
9. **Periodic loss limits** — day/week/month vs. supplied baselines.

```python
decision = eng.check_order(order, portfolio, prices,
                           bar_index=i, equity_high_water_mark=hwm,
                           period_start_equity={"day": day_open_equity})
if decision:            # RiskDecision is truthy when allowed
    broker.submit(order, price, bar_index=i)
```

## Kill switch

Sticky safety flag. Tripped manually (`trip_kill_switch(reason)`) or automatically
when the drawdown limit is breached. While active, **all** orders are denied until
`reset_kill_switch()` is called. This is the platform's emergency-stop.
