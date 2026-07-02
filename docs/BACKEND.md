# Backend Core & Plugin System

This document describes the `backend/` package introduced by the platform
migration (Phases 0 and 1 of [ARCHITECTURE_REVIEW.md](ARCHITECTURE_REVIEW.md)).
It is **additive and backward-compatible**: the legacy `common/`, `inputs/`,
`outputs/`, `scripts/` and `service/` packages continue to work unchanged.

## Design principle: a dependency-light core

`backend/core/*` and `backend/ai/base.py` depend only on the **standard library
+ pydantic**. They deliberately do *not* import the legacy `common` package,
because `common/utils.py` does `from common.gen_features import *`, which pulls in
the full native stack (pandas, ta-lib, numba, tensorflow, lightgbm, sklearn) at
import time.

Keeping the core light means it stays importable and unit-testable in a minimal
environment, and heavy dependencies are pulled in **lazily** only when a plugin
is actually used.

```
backend/
  core/
    jsonc.py          # string-aware JSONC parser
    config.py         # pydantic Config schema + safe loader
    exceptions.py     # platform exception hierarchy
    logging_setup.py  # unified logging
    context.py        # AppContext / ServerState (DI container)
    registry.py       # generic plugin Registry[T]
  ai/
    base.py           # Model interface (train/predict/save/load/score)
    algorithms.py     # lazy algorithm registry (gb/nn/lc/svc adapters)
  plugins.py          # plugin catalog (feature/label/signal/output/collector)
```

## Configuration (`backend.core.config`, `backend.core.jsonc`)

The JSONC parser is **string-aware**. The legacy loader used
`re.sub(r"//.*$", "", s)` which corrupted any value containing `//` — URLs,
`file://` paths, Windows UNC paths. The new parser only treats `//` and `/* */`
as comments outside of string literals, and also tolerates trailing commas.

```python
from backend.core.config import load_config

config = load_config("configs/config-sample-1h.jsonc")  # -> dict
# Validation raises ConfigValidationError on genuine type errors; pass
# validate=False to skip. Unknown keys are preserved (extra="allow").
```

`service/App.py::load_config` now delegates here, so every existing script and
the online service get the bug fix automatically (validation is advisory there —
a failure logs a warning but does not block loading, preserving compatibility).

## Logging (`backend.core.logging_setup`)

A single idempotent entry point replaces the hardcoded `basicConfig(filename=...,
level=DEBUG)` in `server.py` and the `print()`-based logging in scripts.

```python
from backend.core.logging_setup import configure_logging, get_logger

configure_logging(level="INFO", log_file="server.log")  # once, at startup
log = get_logger(__name__)
```

It only manages handlers it installed (marked with a private attribute), so it
never clobbers handlers added by other tools (e.g. pytest's log capture). Level
can also be driven by the `ITB_LOG_LEVEL` environment variable.

## DI context (`backend.core.context`)

`AppContext` groups configuration + runtime `ServerState` + collaborators
(`model_store`, `analyzer`) into one injectable object — the replacement seed for
the global `service.App` God-object. Passing an `AppContext` explicitly makes the
code testable and lets multiple symbols/strategies coexist.

```python
from backend.core.context import AppContext

ctx = AppContext.from_config_file("configs/config-sample-1h.jsonc")
ctx.symbol            # "BTCUSDT"
ctx.state.problems_exist()  # False
```

## Plugin registry (`backend.core.registry`)

`Registry[T]` replaces the string `if/elif` dispatch chains. Plugins can be
registered eagerly, as a decorator, or lazily (a factory built on first use).

```python
from backend.core.registry import Registry

reg: Registry = Registry("feature generator")

@reg.register("my_generator")                 # decorator
def my_generator(df, config): ...

reg.register_lazy("heavy", lambda: _import())  # built on first get()
reg.get("my_generator")                        # resolve (aliases supported)
```

## Model interface (`backend.ai.base`, `backend.ai.algorithms`)

`Model` is the common contract for interchangeable models
(`train` / `predict` / `save` / `load` / `score`). `algorithm_registry` maps the
config `algo` strings (`gb`, `nn`, `lc`, `svc`) to `LegacyAlgorithm` adapters that
lazily import the existing `common/classifier_*` functions — the registry-based
replacement for the duplicated `if/elif algo_type` dispatch.

```python
from backend.ai.algorithms import train_algorithm, predict_algorithm

model_pair = train_algorithm("gb", df_X, df_y, model_config)   # (model, scaler)
scores = predict_algorithm("gb", model_pair, df_X_test, model_config)
```

## Plugin catalog (`backend.plugins`)

Declares one registry per plugin family and populates each with the built-in
plugins that live in the legacy `if/elif` chains, using the **exact same names**
so existing configs resolve unchanged. All entries are lazy, so importing the
catalog does not import pandas / ta-lib / the venue SDKs.

| Registry | Built-in names |
|---|---|
| `feature_generator_registry` | `itblib`, `depth`, `tsfresh`, `talib`, `itbstats` |
| `label_generator_registry` | `highlow`, `highlow2`, `topbot`, `topbot2` |
| `signal_generator_registry` | `smoothen`, `combine`, `threshold_rule`, `threshold_rule2` |
| `output_generator_registry` | `score_notification_model`, `diagram_notification_model`, `trader_simulation`, `trader_binance`, `trader_mt5` |
| `collector_registry` | `binance`, `mt5` |
| `downloader_registry` | `binance`, `yahoo`, `mt5` |

Extend the platform without editing core:

```python
from backend.plugins import feature_generator_registry
feature_generator_registry.register("my_generator", my_fn)
```

> **Next phase (full environment):** rewire `common/generators.py`,
> `inputs/__init__.py` and `outputs/__init__.py` to resolve through these
> registries, removing the `if/elif` chains. Deferred here because verifying no
> regression requires executing the pandas/ta-lib code paths.

## Developing & testing

```bash
pip install pydantic pytest ruff mypy   # foundation + tooling (no native stack)
python -m pytest tests/backend/         # backend suite (fast, no heavy deps)
python -m ruff check backend/           # lint
python -m mypy                          # type-check backend/
```

The full legacy suite (`tests/test_*.py`) requires the native ML/TA stack and
skips automatically (`pytest.importorskip`) when it is absent. CI runs the
backend suite on every push/PR (`.github/workflows/ci.yml`).
