"""Tests for the AI model interface and algorithm registry."""

import sys
import types

import pytest

from backend.ai.algorithms import (
    LegacyAlgorithm,
    algorithm_registry,
    get_algorithm,
    predict_algorithm,
    train_algorithm,
)
from backend.ai.base import Model
from backend.core.exceptions import UnknownPluginError

# --- Model interface ---


class InMemoryModel(Model):
    """A trivial concrete Model used to exercise the interface contract."""

    algo_type = "inmem"

    def __init__(self) -> None:
        self._offset = 0.0

    def train(self, X, y, params=None):
        self._offset = float((params or {}).get("offset", 0.0))
        return self

    def predict(self, X):
        return [x + self._offset for x in X]

    def save(self, path):
        pass

    @classmethod
    def load(cls, path):  # pragma: no cover - not used here
        return cls()

    def compute_metrics(self, y_true, y_pred):
        errors = [abs(a - b) for a, b in zip(y_true, y_pred, strict=False)]
        return {"mae": sum(errors) / len(errors) if errors else 0.0}


def test_model_cannot_be_instantiated_directly():
    with pytest.raises(TypeError):
        Model()  # abstract


def test_inmemory_model_lifecycle():
    m = InMemoryModel().train([1, 2, 3], [1, 2, 3], params={"offset": 1})
    assert m.predict([1, 2, 3]) == [2, 3, 4]
    assert "inmem" in repr(m)


def test_model_score_uses_compute_metrics():
    m = InMemoryModel().train([], [], params={"offset": 0})
    scores = m.score([1, 2, 3], [1, 2, 3])
    assert scores == {"mae": 0.0}


def test_default_compute_metrics_raises():
    class Bare(Model):
        def train(self, X, y, params=None):
            return self

        def predict(self, X):
            return X

        def save(self, path):
            pass

        @classmethod
        def load(cls, path):
            return cls()

    with pytest.raises(NotImplementedError):
        Bare().score([1], [1])


# --- Algorithm registry ---


def test_default_algorithms_registered():
    assert set(algorithm_registry.names()) >= {"gb", "nn", "lc", "svc"}


def test_algorithm_metadata_correct():
    gb = get_algorithm("gb")
    assert gb.module == "common.classifier_gb"
    assert gb.train_func == "train_gb"
    assert gb.predict_func == "predict_gb"


def test_unknown_algorithm_raises():
    with pytest.raises(UnknownPluginError):
        get_algorithm("does-not-exist")


def test_lazy_dispatch_via_injected_module():
    """train/predict resolve the implementation lazily by import path."""
    fake = types.ModuleType("fake_algo_mod")
    fake.train_fake = lambda X, y, cfg: ("model", "scaler")
    fake.predict_fake = lambda mp, X, cfg: ["p0", "p1"]
    sys.modules["fake_algo_mod"] = fake
    try:
        algorithm_registry.register(
            "fake",
            LegacyAlgorithm("fake", "fake_algo_mod", "train_fake", "predict_fake"),
        )
        assert train_algorithm("fake", None, None, {}) == ("model", "scaler")
        assert predict_algorithm("fake", ("model", "scaler"), None, {}) == ["p0", "p1"]
    finally:
        algorithm_registry.unregister("fake")
        del sys.modules["fake_algo_mod"]


def test_importing_algorithms_does_not_import_ml_stack():
    """Registering adapters must not import lightgbm/tensorflow/sklearn."""
    # algo_mod was imported at test-module import; the heavy libs must be absent
    # (they are not installed in the minimal env, and must not be required).
    assert "lightgbm" not in sys.modules
    assert "tensorflow" not in sys.modules
    # The adapter objects exist without their backends being imported.
    assert isinstance(get_algorithm("gb"), LegacyAlgorithm)
