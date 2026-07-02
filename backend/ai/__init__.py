"""AI engine: a modular, interchangeable-model layer.

Provides a common :class:`~backend.ai.base.Model` interface and a lazy algorithm
registry that wraps the legacy ``common/classifier_*`` functions without
importing the heavy ML stack (lightgbm / tensorflow / sklearn) at module import
time. See ``docs/ARCHITECTURE_REVIEW.md`` (STEP 5).
"""
