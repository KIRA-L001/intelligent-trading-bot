"""Backend package for the AI Quantitative Trading Platform.

This package is the new home for the platform's modular architecture. During the
incremental migration it lives alongside the original top-level packages
(``common``, ``inputs``, ``outputs``, ``scripts``, ``service``) and provides
foundation services (configuration, logging, dependency-injection context and
plugin registries) that the legacy code can adopt without breaking changes.

See ``docs/ARCHITECTURE_REVIEW.md`` for the full migration plan.
"""

__all__ = ["__version__"]

__version__ = "0.9.dev"
