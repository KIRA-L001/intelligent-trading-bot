# API & Database

`backend/api/` (FastAPI) and `backend/database/` (SQLAlchemy 2.0) expose the
platform over HTTP and persist its records (STEPs 14 & 16). Both are pure-Python
and fully integration-tested with FastAPI's `TestClient` against in-memory SQLite.

## Database — `backend/database`

`Database` owns the engine and hands out sessions. Defaults to a local SQLite
file; set `ITB_DATABASE_URL` (or pass `url=`) for PostgreSQL.

```python
from backend.database import Database, Trade

db = Database()                                   # sqlite:///itb.db (auto-created)
# db = Database("postgresql+psycopg://user:pw@host/itb")

with db.session_scope() as s:                     # commits on success, rolls back on error
    s.add(Trade(symbol="BTCUSDT", side="buy", quantity=0.1, price=68000))
```

In-memory SQLite (`sqlite:///:memory:`) uses a `StaticPool` so the single
connection is shared across threads — required for FastAPI's threadpool.

### Models

| Model | Table | Purpose |
|---|---|---|
| `Trade` | `trades` | Executed paper/live fills (default `mode="paper"`) |
| `Signal` | `signals` | Aggregated trade signals (buy/sell/hold + score + reason) |
| `Prediction` | `predictions` | Per-model, per-label prediction scores |
| `Experiment` | `experiments` | Research runs: JSON `config` in, JSON `metrics` out |
| `RiskLog` | `risk_logs` | Audit trail of risk-engine decisions |

All timestamps are timezone-aware UTC; JSON columns map to JSONB on PostgreSQL.

## API — `backend/api`

```python
from backend.api import create_app
app = create_app()                 # wires a Database + paper broker + risk engine
# uvicorn backend.api.app:create_app --factory
```

`create_app(database=None, initial_cash=..., risk_limits=...)` returns a
configured `FastAPI`. The app holds an in-process **paper** trading session
(default mode) with a `RiskEngine` gating every order.

### Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness + version + mode (`paper`) |
| `POST` | `/signals` | Persist a signal (`symbol`, `score`, `action`, `reason`) |
| `GET` | `/signals` | List recent signals |
| `POST` | `/paper/orders` | Submit a paper order (risk-gated); fills persist as `Trade`s |
| `GET` | `/paper/portfolio` | Cash, equity, PnL, exposure snapshot |
| `GET` | `/paper/trades` | Recorded trades |
| `POST` | `/backtest` | Run a backtest over posted bars, return metrics + equity curve |

Interactive OpenAPI docs are available at `/docs` when the server runs.

### Examples

```bash
curl localhost:8000/health

curl -X POST localhost:8000/paper/orders \
  -H 'content-type: application/json' \
  -d '{"symbol":"BTCUSDT","side":"buy","quantity":0.1,"price":68000}'

curl -X POST localhost:8000/backtest -H 'content-type: application/json' -d '{
  "symbol":"BTCUSDT","initial_cash":1000,
  "bars":[{"close":100,"action":"buy"},{"close":110},{"close":120,"action":"sell"}]
}'
```

A risk-rejected order returns `201` with `status="rejected"` and a
`reject_reason`, and is **not** persisted — the risk engine is the gate every
order passes, in the API exactly as in backtests and paper trading.

## Notes

* Default mode is **PAPER**; a live broker (same `Broker` interface) will require
  explicit venue + credentials configuration.
* Routes are currently in one module for clarity; they split into a `routes/`
  package as the surface grows. A WebSocket channel for live prices/portfolio
  updates is the next real-time addition (STEP 14).
