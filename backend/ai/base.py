"""The common model interface.

STEP 5 of the plan asks for interchangeable models behind one interface:
``train`` / ``predict`` / ``save`` / ``load`` / ``score``. The legacy classifiers
(``common/classifier_gb.py`` etc.) are free functions returning ``(model, scaler)``
tuples; :class:`Model` is the object-oriented contract that new models implement
and that adapters wrap the legacy functions in (see
:mod:`backend.ai.algorithms`).

This module is dependency-light: it imports only the standard library. Concrete
models may of course import their own backends, but the *interface* does not
force any heavy import.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class Model(ABC):
    """Abstract base class for all prediction models.

    Implementations wrap a concrete estimator (sklearn, lightgbm, keras, a
    neural net, ...) and expose a uniform lifecycle so the rest of the platform
    can treat every algorithm identically.
    """

    #: Short algorithm identifier (e.g. ``"gb"``, ``"nn"``). Set by subclasses.
    algo_type: str = ""

    @abstractmethod
    def train(self, X: Any, y: Any, params: dict[str, Any] | None = None) -> Model:
        """Fit the model to features *X* and target *y*.

        :param X: Feature matrix (e.g. a pandas DataFrame).
        :param y: Target vector.
        :param params: Optional hyper-parameters / training options.
        :return: ``self``, to allow fluent chaining.
        """

    @abstractmethod
    def predict(self, X: Any) -> Any:
        """Return predictions/scores for feature matrix *X*.

        :param X: Feature matrix aligned with training features.
        :return: Predictions (typically a pandas Series of scores).
        """

    @abstractmethod
    def save(self, path: str | Path) -> None:
        """Persist the trained model to *path*."""

    @classmethod
    @abstractmethod
    def load(cls, path: str | Path) -> Model:
        """Load a previously saved model from *path*."""

    def score(self, X: Any, y_true: Any) -> dict[str, float]:
        """Evaluate the model on *X* against *y_true*.

        The default implementation predicts and delegates to
        :meth:`compute_metrics`. Subclasses may override for bespoke scoring.

        :param X: Feature matrix.
        :param y_true: Ground-truth target.
        :return: A mapping of metric name to value.
        """
        y_pred = self.predict(X)
        return self.compute_metrics(y_true, y_pred)

    def compute_metrics(self, y_true: Any, y_pred: Any) -> dict[str, float]:
        """Compute evaluation metrics. Override in subclasses.

        Kept separate from :meth:`score` so metrics can be computed on
        already-available predictions without re-running inference.
        """
        raise NotImplementedError(
            f"{type(self).__name__} does not implement compute_metrics()"
        )

    def __repr__(self) -> str:
        return f"{type(self).__name__}(algo_type={self.algo_type!r})"
