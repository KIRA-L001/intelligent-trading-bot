"""The platform plugin catalog.

This module declares one :class:`~backend.core.registry.Registry` per plugin
family and populates each with the plugins that today live inside the ``if/elif``
chains of ``common/generators.py``, ``inputs/__init__.py`` and
``outputs/__init__.py``. It is the single, extensible source of truth that
replaces those chains (P3).

Every entry is registered **lazily**: the value is a zero-argument factory that
imports the legacy implementation only when the plugin is first requested. That
means importing this catalog does *not* import pandas, ta-lib, tensorflow or the
venue SDKs -- adding or listing plugins is cheap and safe in any environment,
and heavy dependencies are pulled in only when a plugin is actually used.

Third-party code can extend the platform without editing core::

    from backend.plugins import feature_generator_registry
    feature_generator_registry.register("my_generator", my_fn)

Names are kept byte-for-byte identical to the legacy dispatch so existing
configuration files resolve unchanged.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

from backend.core.registry import Registry


def _lazy(module: str, func: str) -> Callable[[], Any]:
    """Return a factory that imports ``module`` and returns its ``func`` attr."""

    def _factory() -> Any:
        mod = importlib.import_module(module)
        return getattr(mod, func)

    return _factory


def _lazy_tuple(module: str, *funcs: str) -> Callable[[], Any]:
    """Return a factory that imports ``module`` and returns a tuple of attrs.

    Used for collectors, whose factory yields a ``(fetch, health)`` pair. The
    string-based import means static type checkers do not follow (and therefore
    do not type-check) the legacy target module.
    """

    def _factory() -> Any:
        mod = importlib.import_module(module)
        return tuple(getattr(mod, f) for f in funcs)

    return _factory


# --- Registries (one per plugin family) ---

#: Feature generators applied during the feature-engineering stage.
feature_generator_registry: Registry[Callable[..., Any]] = Registry("feature generator")

#: Label generators applied during the label-generation stage.
label_generator_registry: Registry[Callable[..., Any]] = Registry("label generator")

#: Signal (post-prediction) generators applied during the signal stage.
signal_generator_registry: Registry[Callable[..., Any]] = Registry("signal generator")

#: Output generators (notifiers and traders) applied during the output stage.
output_generator_registry: Registry[Callable[..., Any]] = Registry("output generator")

#: Online collectors, keyed by venue. Factories return a ``(fetch_klines,
#: health_check)`` pair, mirroring ``inputs.get_collector_functions``.
collector_registry: Registry[Callable[..., Any]] = Registry("collector")

#: Batch downloaders, keyed by venue. Factories return a ``download_klines``
#: callable, mirroring ``inputs.get_download_functions``.
downloader_registry: Registry[Callable[..., Any]] = Registry("downloader")


def _register_feature_generators() -> None:
    # Mirrors common/generators.py::generate_feature_set feature branches.
    m = "common.gen_features"
    feature_generator_registry.register_lazy("itblib", _lazy(m, "generate_features_itblib"))
    feature_generator_registry.register_lazy("depth", _lazy(m, "generate_features_depth"))
    feature_generator_registry.register_lazy("tsfresh", _lazy(m, "generate_features_tsfresh"))
    feature_generator_registry.register_lazy("talib", _lazy(m, "generate_features_talib"))
    feature_generator_registry.register_lazy("itbstats", _lazy(m, "generate_features_itbstats"))


def _register_label_generators() -> None:
    # Mirrors the label branches of generate_feature_set.
    label_generator_registry.register_lazy(
        "highlow", _lazy("common.gen_labels_highlow", "generate_labels_highlow")
    )
    label_generator_registry.register_lazy(
        "highlow2", _lazy("common.gen_labels_highlow", "generate_labels_highlow2")
    )
    label_generator_registry.register_lazy(
        "topbot", _lazy("common.gen_labels_topbot", "generate_labels_topbot")
    )
    label_generator_registry.register_lazy(
        "topbot2", _lazy("common.gen_labels_topbot", "generate_labels_topbot2")
    )


def _register_signal_generators() -> None:
    # Mirrors the signal branches of generate_feature_set.
    m = "common.gen_signals"
    signal_generator_registry.register_lazy("smoothen", _lazy(m, "generate_smoothen_scores"))
    signal_generator_registry.register_lazy("combine", _lazy(m, "generate_combine_scores"))
    signal_generator_registry.register_lazy("threshold_rule", _lazy(m, "generate_threshold_rule"))
    signal_generator_registry.register_lazy("threshold_rule2", _lazy(m, "generate_threshold_rule2"))


def _register_output_generators() -> None:
    # Mirrors common/generators.py::output_feature_set branches.
    output_generator_registry.register_lazy(
        "score_notification_model",
        _lazy("outputs.notifier_scores", "send_score_notification"),
    )
    output_generator_registry.register_lazy(
        "diagram_notification_model",
        _lazy("outputs.notifier_diagram", "send_diagram"),
    )
    output_generator_registry.register_lazy(
        "trader_simulation",
        _lazy("outputs.notifier_trades", "trader_simulation"),
    )
    output_generator_registry.register_lazy(
        "trader_binance", _lazy("outputs.trader_binance", "trader_binance")
    )
    output_generator_registry.register_lazy(
        "trader_mt5", _lazy("outputs.trader_mt5", "trader_mt5")
    )


def _register_collectors() -> None:
    # Mirrors inputs/__init__.py venue dispatch. Factory returns (fetch, health).
    collector_registry.register_lazy(
        "binance",
        _lazy_tuple("inputs.collector_binance", "fetch_klines", "health_check"),
    )
    collector_registry.register_lazy(
        "mt5",
        _lazy_tuple("inputs.collector_mt5", "fetch_klines", "health_check"),
    )

    downloader_registry.register_lazy(
        "binance", _lazy("inputs.collector_binance", "download_klines")
    )
    downloader_registry.register_lazy(
        "yahoo", _lazy("inputs.collector_yahoo", "download_klines")
    )
    downloader_registry.register_lazy(
        "mt5", _lazy("inputs.collector_mt5", "download_klines")
    )


def register_builtins() -> None:
    """Register all built-in plugins. Idempotent-safe on a fresh interpreter."""
    _register_feature_generators()
    _register_label_generators()
    _register_signal_generators()
    _register_output_generators()
    _register_collectors()


register_builtins()
