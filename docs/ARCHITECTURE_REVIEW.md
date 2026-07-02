# Architecture Review — Intelligent Trading Bot → AI Quantitative Trading Platform

> **Status:** STEP 1 deliverable. This is an analysis document only. **No production code is modified by this document.**
> **Scope reviewed:** all 46 Python modules (`common/`, `inputs/`, `outputs/`, `scripts/`, `service/`, `tests/`), configuration samples, and packaging.
> **Date:** 2026-07-02

---

## 1. Executive Summary

The existing project is a **config-driven, single-symbol ML trading pipeline** with a genuinely good conceptual backbone: a strict separation between *offline* (batch training) and *online* (streaming prediction) modes, with a design guarantee that the **same derived features are computed in both modes**. That guarantee is the crown jewel of the codebase and must be preserved through every refactor.

The pipeline is clean *as a data-flow concept* but is implemented as a **big ball of mud at the wiring level**: a global mutable `App` singleton holds configuration, runtime state, and account balances together; feature/label/signal/algorithm selection is done via **long `if/elif` string-dispatch chains**; and layering is inverted (`common/` core code imports from the `service/` application shell). There is almost no validation, typing, structured logging, testing, or persistence beyond CSV/parquet files.

**The good news:** the config-driven, stage-based design maps almost 1:1 onto the target modular architecture. The `if/elif` dispatch chains are the natural seams to convert into **plugin registries**. We can reach the target platform *incrementally* — introducing a registry, a typed config, and a DI-friendly context — **without rewriting the pipeline logic**, which is exactly the constraint the project requires.

**Overall grade:** solid research prototype (B− for the domain design, D for production-readiness / software engineering hygiene). The path to "production-grade platform" is an *architecture and infrastructure* problem, not an algorithm problem.

---

## 2. Current Architecture (as-is)

### 2.1 Batch (offline) pipeline

Each stage is a standalone `click` CLI script under `scripts/`, sharing one config file:

```
download → merge → features → labels → train → predict → signals → output
(scripts.download)  (merge)  (features) (labels) (train) (predict) (signals) (output)
```

Every stage loads a file, adds columns to a single wide pandas DataFrame, and writes a file. File names and folders are **convention-based** (`data.csv`, `features.csv`, `matrix.csv`, `predictions.csv`, keyed by `data_folder/symbol/`).

### 2.2 Online (streaming) service

`service/server.py` runs an **APScheduler** cron job on the data frequency (`freq`). Each tick:

1. `main_collector_task()` → venue collector fetches latest klines → `Analyzer.append_data()` merges them.
2. `Analyzer.analyze()` (run in a thread executor) recomputes derived features → applies ML models → computes signals, but **only for "dirty" tail rows** (incremental recompute — this is the offline/online parity mechanism).
3. `output_feature_set()` dispatches to notifiers / traders.

`common/analyzer.py` is the in-memory rolling-window "database" holding the live DataFrame and the dirty-row bookkeeping.

### 2.3 Central dispatch (`common/generators.py`)

The heart of the system. Four functions:

- `generate_feature_set()` — a ~45-line `if/elif` chain mapping a generator **name string** (`"talib"`, `"itbstats"`, `"highlow2"`, `"combine"`, `"threshold_rule"`, …) to a function. Falls back to `resolve_generator_name()` (dotted-path import) for custom generators.
- `predict_feature_set()` / `train_feature_set()` — `if/elif` on `algo_type` (`"gb"`, `"nn"`, `"lc"`, `"svc"`) to select the classifier module.
- `output_feature_set()` — `if/elif` on output generator name.

### 2.4 Model abstraction

Models are `(model, scaler)` tuples ("model pairs"), persisted as `.pickle` + `.scaler` (joblib) files named `{label}_{algo}`. `common/model_store.py` maintains **two parallel conventions**: `model_pairs` (label-algo naming) and a newer `model_registry` (named arbitrary objects). Classifiers (`classifier_gb/nn/lc/svc.py`) expose free functions `train_X()/predict_X()` — **no shared interface class**.

### 2.5 Venue abstraction

`inputs/__init__.py` and `outputs/__init__.py` map a `Venue` enum (`binance`, `mt5`, `yahoo`) to collector/trader functions via `if/elif`. Traders (`outputs/trader_binance.py`, `trader_mt5.py`) read and mutate the global `App` state directly.

### 2.6 Dependency diagram (as-is)

```mermaid
graph TD
    subgraph scripts["scripts/ (CLI entrypoints)"]
        download & merge & features & labels & train & predict & signals & output & simulate & predict_rolling
    end
    subgraph service["service/ (app shell)"]
        App["App (global singleton:<br/>config + state + account)"]
        server["server.py (scheduler loop)"]
    end
    subgraph common["common/ (core logic)"]
        analyzer & generators & model_store
        gen_features & gen_labels & gen_signals
        classifiers["classifier_gb/nn/lc/svc"]
        backtesting & utils & types
    end
    subgraph inputs["inputs/ (collectors)"]
        collector_binance & collector_mt5 & collector_yahoo
    end
    subgraph outputs["outputs/ (notifiers + traders)"]
        notifier_scores & notifier_trades & notifier_diagram
        trader_binance & trader_mt5
    end

    scripts -->|"from service.App import *"| App
    scripts --> common
    server --> App
    server --> analyzer
    server --> inputs
    server --> outputs
    analyzer --> generators
    generators --> gen_features & gen_labels & gen_signals & classifiers
    generators -.->|"lazy import (reverse dep!)"| outputs
    outputs -.->|"read/mutate globals"| App
    inputs -.->|"read globals"| App
    train -.->|"from service.App import *"| App

    classDef bad fill:#ffdddd,stroke:#cc0000;
    class App bad;
```

**The two dotted red-flag edges** (`generators → outputs`, and everything → `App`) are the coupling that must be broken to reach a testable, layered architecture.

---

## 3. Problems (ranked by severity)

### 🔴 P1 — Global mutable `App` singleton (God object)
`service/App.py` holds **config + runtime state + account balances + order status + scheduler + event loop** as class attributes. Every layer reaches into it (`from service.App import *`). Consequences: no test isolation, no multi-symbol/multi-strategy instances, not thread-safe, impossible to reason about state ownership. **This is the #1 blocker for everything downstream** (multi-asset, API, paper+live side-by-side).

### 🔴 P2 — Inverted layering: `common/` (core) depends on `service/` (shell)
`scripts/train.py` and others do `from service.App import *`, and `common/generators.py` lazily imports `outputs.*`. Core logic should have **zero** knowledge of the app shell or the delivery/output layer. Right now the dependency graph has cycles through globals.

### 🔴 P3 — String `if/elif` dispatch instead of a plugin registry
Despite the README advertising "extensible feature generators", adding a generator, algorithm, venue, notifier, or (future) strategy requires **editing core files** (`generators.py`, `inputs/__init__.py`, `outputs/__init__.py`, `model_store.py`). This violates open/closed and blocks the "everything is a plugin" goals in STEPs 4/5/8.

### 🟠 P4 — No configuration validation; fragile config loader
`load_config()` strips comments with `re.sub(r"//.*$", ...)` — this **corrupts any `//` inside string values** (e.g. URLs, Windows UNC paths) and silently mangles config. Config is a free-form `dict` with implicit required keys (`predict_length`, `append_overlap_records`, `features_horizon`) that raise `KeyError` deep in `Analyzer.__init__` if missing. No schema, no defaults contract, no type coercion.

### 🟠 P5 — Inconsistent, unstructured logging & error handling
- `server.py` hardcodes `logging.basicConfig(filename="server.log", level=DEBUG)`; scripts use bare `print()`.
- Broad `except Exception as e: log.error(...); return` swallows stack traces and returns **sentinel ints** (`0`/`1`) inconsistently mixed with `None`.
- `ModelStore.load_models()` sets `model_object = None` on *any* exception with no log — a missing/corrupt model fails **silently at predict time**.

### 🟠 P6 — No real persistence / data layer
Everything is CSV/parquet keyed by folder conventions. No database → no trade journal, no experiment tracking, no signal history, no audit log, no concurrent access. STEPs 12/16 require this.

### 🟠 P7 — Simplistic backtesting
`common/backtesting.py` is a single-pass alternating buy/sell loop. **No fees, slippage, latency, position sizing, or portfolio.** No Sharpe/Sortino/Calmar/drawdown/profit-factor. `simulate.py` does grid search over thresholds only. Far from STEP 11.

### 🟡 P8 — Weak typing & pseudo-dataclasses
Sparse type hints. `common/types.py` declares `balance: Decimal = "10000"` (a **str** assigned to a `Decimal`-annotated field) and uses class attributes as shared mutable defaults (`AccountBalances`) — a latent aliasing bug.

### 🟡 P9 — `import *` pervasively
`from common.model_store import *`, `from common.utils import *`, `from outputs.notifier_trades import *`, etc. Namespace pollution, hidden dependencies, and real circular-import risk once modules grow.

### 🟡 P10 — Testing & CI essentially absent
3 test files; `pytest`/`ruff`/`mypy` are **commented out** in `pyproject.toml`. No CI, no coverage, no regression/backtest tests. No `Dockerfile`, no compose, no health checks.

### 🟡 P11 — Insecure model persistence
`pickle.load` on model files = arbitrary code execution if a model file is tampered with. Also version-fragile across sklearn/keras upgrades.

### 🟡 P12 — Concurrency plumbing is ad-hoc
Manual `asyncio.new_event_loop()`, private-attr hack `App.sched._eventloop = App.loop`, mixing `run_in_executor` with cron. Works, but fragile and hard to extend to websockets/API.

---

## 4. Code Smells (specific)

| Smell | Location | Note |
|---|---|---|
| God object | `service/App.py:19` | config + state + balances in one global |
| Long method / dispatch | `common/generators.py:40-93` | `if/elif` generator switch |
| Duplicated dispatch | `generators.py` train/predict + `model_store.py` | algo `if/elif` repeated |
| Reverse dependency | `common/generators.py:243` | core imports `outputs.*` |
| Wrong-typed field | `common/types.py:20-21` | `Decimal = "10000"` (str) |
| Mutable class default | `common/types.py:9` | `AccountBalances` shared attrs |
| Regex comment stripper | `service/App.py:231` | breaks `//` in strings |
| Silent failure | `model_store.py:92-93` | `except: model_object = None` |
| Magic strings | everywhere | file names, algo types, generator names |
| `import *` | ~15 modules | namespace pollution |
| `print()` for logging | all `scripts/*` | not captured/leveled |
| Hardcoded paths | `App.config["data_folder"] = "C:/DATA_ITB"` | non-portable default |
| Dead/commented code | `App.py`, `server.py` | many commented blocks |
| Not-implemented branch | `inputs/__init__.py:7` | Yahoo online raises |

---

## 5. Target Folder Structure — Mapping & Gaps

The requested target (`backend/{api,ai,market_data,indicators,features,labels,strategies,execution,broker,paper_trading,backtesting,optimization,research,portfolio,risk,scheduler,websocket,notifications,services,database,models}`, `frontend/`, `shared/`, `docs/`, `tests/`) maps onto today's code as follows:

| Target module | Reuse from today | Status |
|---|---|---|
| `market_data/` | `inputs/collector_*` | ✅ reuse + expand venues |
| `indicators/`, `features/` | `common/gen_features*`, `my_feature_example` | ✅ reuse behind registry |
| `labels/` | `common/gen_labels_*` | ✅ reuse |
| `ai/` (models) | `common/classifier_*`, `model_store` | ✅ wrap in `Model` interface |
| `strategies/` | `common/gen_signals` (partial) | 🟡 signals ≈ proto-strategy; needs plugin API |
| `backtesting/` | `common/backtesting`, `scripts/simulate`, `predict_rolling` | 🟡 keep walk-forward, rebuild engine |
| `scheduler/` | `service/server.py` (APScheduler) | ✅ reuse |
| `notifications/` | `outputs/notifier_*` | ✅ reuse behind registry |
| `broker/`, `execution/` | `outputs/trader_*` | 🟡 extract broker interface |
| `services/` | `common/analyzer`, `common/generators` | ✅ becomes orchestration core |
| `risk/`, `paper_trading/`, `portfolio/`, `optimization/`, `research/`, `api/`, `websocket/`, `database/`, `models/` (ORM) | — | ❌ **new** |
| `frontend/` | — | ❌ **new** (Next.js) |
| `shared/` | `common/types`, `common/utils` (split) | 🟡 extract shared DTOs/enums |

**Guiding principle:** introduce `backend/` as the new home and **re-export** existing modules from it (thin shims) so imports keep working during migration → backward compatibility (a hard project requirement).

---

## 6. Improvement Plan (phased, incremental, non-breaking)

Sequenced so that **each phase compiles, keeps existing CLIs/service working, and lands independently** (per the project's development rules: one module → test → document → commit).

**Phase 0 — Foundations (enables everything, no behavior change)**
1. Turn on tooling: enable `pytest`/`ruff`/`mypy` in `pyproject`, add `ruff`/`mypy` config, add a minimal CI workflow. Fix the 3 existing tests to run green.
2. Introduce **`AppContext`** dataclass (config + model_store + analyzer + state) and make `App` a thin backward-compat façade over it. No call sites change yet.
3. Replace the regex comment-stripper with a proper JSONC parser; add a **pydantic `Config` schema** with defaults + validation, loaded into `AppContext`. `App.config` stays a dict view for compat.
4. Standardize logging (one `logging` setup module, structured formatter, per-module loggers; scripts log instead of print).

**Phase 1 — Plugin registries (breaks the `if/elif` chains, unblocks extensibility)**
5. Add a generic `Registry` + decorator; register existing feature/label/signal generators, algorithms, venues, notifiers. `generators.py` dispatch becomes `registry.get(name)`. Fully backward compatible (same names).
6. Define the **`Model` interface** (`train/predict/save/load/score`) and wrap `classifier_gb/nn/lc/svc` as adapters. `ModelStore` keeps current file layout.

**Phase 2 — Layering & DI cleanup**
7. Move core into `backend/` packages with re-export shims from `common/`, `inputs/`, `outputs/`. Break `common → outputs` reverse dep by inverting it (outputs register themselves).
8. Replace `import *` with explicit imports incrementally; add type hints module-by-module.

**Phase 3 — New capability modules (the platform)**
9. `database/` (SQLAlchemy + Postgres + Alembic; Redis for cache/pubsub) — trades, signals, predictions, experiments, models, risk logs.
10. `risk/` engine (every order passes it) → `paper_trading/` engine (default mode) → `broker/` interface (paper/live switch).
11. `backtesting/` v2 (fees/slippage/latency, walk-forward reusing `predict_rolling`, Monte-Carlo, full metrics + HTML/PDF reports).
12. `ai/` explainability (SHAP + report), `research/` (Optuna, experiment DB, leaderboard), `strategies/` plugin API + regime detection, `optimization/`.
13. `api/` (FastAPI) + `websocket/` (real-time) + `notifications/` expansion.
14. `frontend/` (Next.js + shadcn + TradingView).

**Phase 4 — DevOps & docs**
15. Docker/Compose, Prometheus/Grafana, GitHub Actions, health checks; the STEP 20 documentation set.

---

## 7. Non-Negotiable Constraints (carried into every phase)

1. **Preserve offline/online feature parity** — the single most valuable property of this codebase.
2. **Backward compatibility** — existing config files and `python -m scripts.*` / `service.server` entrypoints keep working via shims.
3. **Default mode = PAPER.** Live trading requires explicit, separate opt-in config.
4. **No profit guarantees** — this is a research/education/portfolio-grade platform.
5. **Incremental delivery** — one module at a time; every module compiles and is tested + documented before the next.

---

## 7a. Progress Log

- ✅ **Phase 0 — Foundations** (complete): safe JSONC parser + pydantic `Config`
  (P4 fixed), unified logging (P5), `AppContext`/`ServerState` DI seed (P1 seam),
  `service.App.load_config` wired to the safe loader, tooling (ruff/mypy/pytest)
  + CI. See [BACKEND.md](BACKEND.md).
- ✅ **Phase 1 — Plugin registries** (complete): generic `Registry[T]`, the
  `Model` interface, a lazy algorithm registry (gb/nn/lc/svc) and the plugin
  catalog (`backend/plugins.py`) with all built-in generator/venue names (P3
  seam). Rewiring the legacy `if/elif` dispatch to consult the registries is the
  next step (deferred to a full ML environment so regressions can be executed).
- Status: 67 backend tests green, ruff + mypy clean; legacy suite skips cleanly
  without the native stack.

## 8. Recommended Starting Point

Begin with **Phase 0** — specifically the `AppContext` + typed `Config` + registry scaffolding — because it is (a) zero-behavior-change, (b) the prerequisite that unlocks DI, testing, multi-asset, and the API, and (c) the safest possible first commit against a codebase with no test safety net.
