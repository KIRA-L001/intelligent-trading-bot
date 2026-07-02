"""Algorithm registry and adapters for the legacy classifiers.

The legacy training/prediction dispatch is a hard-coded ``if/elif`` on an
``algo_type`` string, duplicated across ``common/generators.py`` (train and
predict) and ``common/model_store.py``::

    if algo_type == "gb":
        from common.classifier_gb import train_gb
        ...
    elif algo_type == "nn":
        ...

This module replaces that with a data-driven registry. Each algorithm is a
:class:`LegacyAlgorithm` adapter that knows which module and functions implement
it and imports them **lazily** (only when ``train``/``predict`` is actually
called). Registering the adapters therefore does not import lightgbm, tensorflow
or sklearn, so this module is safe to import in any environment.

Legacy behaviour is preserved exactly: adapters call the existing
``train_*``/``predict_*`` functions with the same ``(df_X, df_y, model_config)``
and ``(model_pair, df_X_test, model_config)`` signatures and return the same
``(model, scaler)`` tuples / prediction series.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

from backend.core.registry import Registry


@dataclass(frozen=True)
class LegacyAlgorithm:
    """Adapter over a legacy classifier module (lazy-importing).

    :param algo_type: The algorithm identifier used in configs (``"gb"`` ...).
    :param module: Dotted module path implementing the algorithm.
    :param train_func: Name of the training function in *module*.
    :param predict_func: Name of the prediction function in *module*.
    """

    algo_type: str
    module: str
    train_func: str
    predict_func: str

    def _resolve(self, func_name: str) -> Any:
        mod = importlib.import_module(self.module)
        return getattr(mod, func_name)

    def train(self, df_X: Any, df_y: Any, model_config: dict[str, Any]) -> Any:
        """Train and return a ``(model, scaler)`` pair (legacy convention)."""
        return self._resolve(self.train_func)(df_X, df_y, model_config)

    def predict(
        self, model_pair: Any, df_X_test: Any, model_config: dict[str, Any]
    ) -> Any:
        """Predict using a ``(model, scaler)`` pair (legacy convention)."""
        return self._resolve(self.predict_func)(model_pair, df_X_test, model_config)


#: The global algorithm registry. Keyed by ``algo_type`` from configuration.
algorithm_registry: Registry[LegacyAlgorithm] = Registry("algorithm")


def _register_defaults() -> None:
    """Register the four algorithms shipped with the legacy code."""
    defaults = [
        LegacyAlgorithm("gb", "common.classifier_gb", "train_gb", "predict_gb"),
        LegacyAlgorithm("nn", "common.classifier_nn", "train_nn", "predict_nn"),
        LegacyAlgorithm("lc", "common.classifier_lc", "train_lc", "predict_lc"),
        LegacyAlgorithm("svc", "common.classifier_svc", "train_svc", "predict_svc"),
    ]
    for algo in defaults:
        if algo.algo_type not in algorithm_registry:
            algorithm_registry.register(algo.algo_type, algo)


_register_defaults()


def get_algorithm(algo_type: str) -> LegacyAlgorithm:
    """Return the adapter registered for *algo_type*.

    :param algo_type: The algorithm identifier from configuration.
    :raises UnknownPluginError: If no algorithm is registered under *algo_type*.
    """
    return algorithm_registry.get(algo_type)


def train_algorithm(
    algo_type: str, df_X: Any, df_y: Any, model_config: dict[str, Any]
) -> Any:
    """Registry-based replacement for the legacy train ``if/elif`` chain."""
    return get_algorithm(algo_type).train(df_X, df_y, model_config)


def predict_algorithm(
    algo_type: str,
    model_pair: Any,
    df_X_test: Any,
    model_config: dict[str, Any],
) -> Any:
    """Registry-based replacement for the legacy predict ``if/elif`` chain."""
    return get_algorithm(algo_type).predict(model_pair, df_X_test, model_config)
