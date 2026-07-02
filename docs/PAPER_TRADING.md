# Paper Trading

`backend/paper_trading/` is a realistic simulated-execution engine and the
**default trading mode** of the platform (STEP 10). Live trading is a separate,
explicitly-configured broker; paper is what runs unless you opt out.

It builds on the dependency-light domain/portfolio/risk layers:

```
Order/Fill/Position (backend/domain)
        │
   Portfolio (cash + positions, PnL, exposure)
        │
   RiskEngine (pre-trade gate)  ──┐
        │                          │
   PaperBroker (fills, fees, slippage, latency, partials, journal)
```

## Broker interface — `backend/broker`

`Broker` is the venue-agnostic contract (`portfolio`, `submit`). `PaperBroker`
implements it with `is_paper = True`; a future live broker implements the same
interface so strategy/execution code never changes between modes.

## Execution model — `ExecutionConfig`

| Field | Meaning | Default |
|---|---|---|
| `fee_rate` | Commission as a fraction of notional | `0.001` (10 bps) |
| `slippage_rate` | Adverse price move as a fraction of price | `0.0005` (5 bps) |
| `latency_bars` | Bars between submission and fill eligibility | `0` |
| `fill_ratio` | Fraction of the **original** quantity filled per bar | `1.0` |
| `always_fill_market` | Market orders always fill (subject to `fill_ratio`) | `True` |

Modelling details:

* **Slippage** moves the fill price adverse to the side (buys pay more, sells
  receive less).
* **Fees** = `fill_notional * fee_rate`, flowing through to portfolio cash.
* **Latency**: an accepted order becomes *pending* and is eligible to fill from
  `submit_bar + latency_bars` onward.
* **Partial fills**: each eligible bar fills `original_qty * fill_ratio`, so an
  order completes in a fixed `1 / fill_ratio` bars (with a dust rule closing the
  tail). Slicing by the original — not remaining — quantity is what guarantees
  completion.
* **Limit orders** fill only when the slipped price is favourable, and fill *at*
  the limit price.

## Usage

```python
from backend.paper_trading import PaperBroker, ExecutionConfig
from backend.portfolio import Portfolio
from backend.risk import RiskEngine, RiskLimits
from backend.domain import Side

broker = PaperBroker(
    Portfolio(initial_cash=10_000),
    ExecutionConfig(fee_rate=0.001, slippage_rate=0.0005, latency_bars=1),
    risk_engine=RiskEngine(RiskLimits(max_position_pct=0.2)),
)

order = broker.make_order("BTCUSDT", Side.BUY, quantity=0.1, reason="ai_signal")
broker.submit(order, price=close, bar_index=i)   # risk-gated; queued for latency
broker.on_bar(price=close, bar_index=i + 1)       # progresses pending fills

print(broker.stats({"BTCUSDT": close}))           # PnL, exposure, fills, volume
```

For a zero-latency, full-fill config, `submit()` fills immediately and you need
not drive `on_bar()` at all — convenient for quick simulations and tests.

## Journal & statistics

Every fill is appended to `broker.journal` (a list of `Fill`). `broker.stats(prices)`
returns the portfolio snapshot (cash, equity, realized/unrealized PnL, exposure)
plus execution counters (fills, buys, sells, total volume, pending orders). This
is the raw material for the trade-history and analytics pages later.

## Switching to live (future)

The default is always PAPER. A live broker will implement the same `Broker`
interface and require an explicit `venue` + credentials in config; the platform
will refuse to route live orders unless live mode is deliberately enabled.
