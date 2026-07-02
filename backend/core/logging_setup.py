"""Unified logging configuration for the platform.

Replaces the two inconsistent logging styles in the legacy code:

* ``service/server.py`` calls ``logging.basicConfig(filename="server.log",
  level=DEBUG)`` -- a hardcoded file, hardcoded level, and DEBUG in production.
* ``scripts/*`` use bare ``print()`` -- output that cannot be levelled, filtered,
  routed, or timestamped.

:func:`configure_logging` gives a single, idempotent entry point with a
consistent format, optional file output, and a level that can be driven from
configuration or the ``ITB_LOG_LEVEL`` environment variable. It is deliberately
standard-library only.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

DEFAULT_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
DEFAULT_DATEFMT = "%Y-%m-%d %H:%M:%S"
_ENV_LEVEL_VAR = "ITB_LOG_LEVEL"

# Marker attribute stamped on handlers this module creates, so we only ever
# remove our own handlers and never clobber handlers installed by other tools
# (e.g. pytest's log-capture handlers).
_MANAGED_ATTR = "_itb_managed"

# Guard so repeated calls (e.g. multiple scripts importing each other) do not
# stack duplicate handlers on the root logger.
_configured = False


def _managed_handlers(root: logging.Logger) -> list[logging.Handler]:
    """Return the handlers on *root* that were installed by this module."""
    return [h for h in root.handlers if getattr(h, _MANAGED_ATTR, False)]


def _resolve_level(level: int | str | None) -> int:
    """Resolve a level from an explicit value, the environment, or a default.

    :param level: An int level, a level name (``"INFO"``), or None.
    :return: A numeric logging level.
    """
    if level is None:
        level = os.environ.get(_ENV_LEVEL_VAR, "INFO")
    if isinstance(level, str):
        # getLevelNamesMapping (3.11+) is the non-deprecated name->level lookup.
        return logging.getLevelNamesMapping().get(level.upper(), logging.INFO)
    return level


def configure_logging(
    level: int | str | None = None,
    *,
    log_file: str | Path | None = None,
    fmt: str = DEFAULT_FORMAT,
    datefmt: str = DEFAULT_DATEFMT,
    force: bool = False,
) -> logging.Logger:
    """Configure the root logger once with a console (and optional file) handler.

    :param level: Numeric level or name; if None, uses ``$ITB_LOG_LEVEL`` or INFO.
    :param log_file: If given, also write logs to this file.
    :param fmt: Log record format string.
    :param datefmt: Date format string.
    :param force: If True, reconfigure even if already configured (replaces
        existing handlers). Useful in tests.
    :return: The configured root logger.
    """
    global _configured

    root = logging.getLogger()
    if _configured and not force:
        return root

    if force:
        # Remove only handlers we previously installed; leave others alone.
        for handler in _managed_handlers(root):
            root.removeHandler(handler)

    resolved_level = _resolve_level(level)
    root.setLevel(resolved_level)

    formatter = logging.Formatter(fmt=fmt, datefmt=datefmt)

    console = logging.StreamHandler(stream=sys.stderr)
    console.setFormatter(formatter)
    setattr(console, _MANAGED_ATTR, True)
    root.addHandler(console)

    if log_file is not None:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        setattr(file_handler, _MANAGED_ATTR, True)
        root.addHandler(file_handler)

    # Third-party loggers that are noisy at DEBUG.
    logging.getLogger("apscheduler").setLevel(logging.WARNING)

    _configured = True
    return root


def get_logger(name: str) -> logging.Logger:
    """Return a named logger, configuring logging with defaults on first use.

    :param name: Logger name, conventionally the module ``__name__``.
    :return: A :class:`logging.Logger`.
    """
    if not _configured:
        configure_logging()
    return logging.getLogger(name)


def reset_logging() -> None:
    """Remove handlers installed by this module and clear the configured flag.

    Only our own (managed) handlers are removed, so handlers installed by other
    tools (e.g. pytest capture) are preserved. Test helper.
    """
    global _configured
    root = logging.getLogger()
    for handler in _managed_handlers(root):
        root.removeHandler(handler)
    _configured = False
