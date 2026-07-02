"""Tests for the plugin catalog.

The two properties that matter:
1. Every legacy plugin name is present (so existing configs resolve unchanged).
2. Importing the catalog is lazy -- it must not import pandas / ta-lib / the
   venue SDKs, so the platform stays importable in a minimal environment.
"""

import sys

from backend import plugins
from backend.core.registry import Registry


def test_feature_generator_names():
    assert set(plugins.feature_generator_registry.names()) == {
        "itblib",
        "depth",
        "tsfresh",
        "talib",
        "itbstats",
    }


def test_label_generator_names():
    assert set(plugins.label_generator_registry.names()) == {
        "highlow",
        "highlow2",
        "topbot",
        "topbot2",
    }


def test_signal_generator_names():
    assert set(plugins.signal_generator_registry.names()) == {
        "smoothen",
        "combine",
        "threshold_rule",
        "threshold_rule2",
    }


def test_output_generator_names():
    assert set(plugins.output_generator_registry.names()) == {
        "score_notification_model",
        "diagram_notification_model",
        "trader_simulation",
        "trader_binance",
        "trader_mt5",
    }


def test_collector_and_downloader_names():
    assert set(plugins.collector_registry.names()) == {"binance", "mt5"}
    assert set(plugins.downloader_registry.names()) == {"binance", "yahoo", "mt5"}


def test_importing_catalog_is_lazy():
    """Registering built-ins must not import heavy dependencies."""
    for heavy in ("pandas", "talib", "lightgbm", "tensorflow", "binance"):
        assert heavy not in sys.modules, f"{heavy} was imported by the catalog"


def test_registries_are_registry_instances():
    for reg in (
        plugins.feature_generator_registry,
        plugins.label_generator_registry,
        plugins.signal_generator_registry,
        plugins.output_generator_registry,
        plugins.collector_registry,
        plugins.downloader_registry,
    ):
        assert isinstance(reg, Registry)


def test_third_party_can_extend_without_editing_core():
    reg = plugins.feature_generator_registry

    def my_generator():
        return "custom"

    reg.register("my_test_generator", my_generator)
    try:
        assert reg.get("my_test_generator")() == "custom"
    finally:
        reg.unregister("my_test_generator")
