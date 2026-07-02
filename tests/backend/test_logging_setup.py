"""Tests for unified logging configuration."""

import logging

import pytest

from backend.core import logging_setup as ls


@pytest.fixture(autouse=True)
def _reset():
    ls.reset_logging()
    yield
    ls.reset_logging()


def _managed_count() -> int:
    """Count only the handlers this module installed (ignore pytest's)."""
    return len(ls._managed_handlers(logging.getLogger()))


def test_configure_adds_console_handler():
    root = ls.configure_logging(level="INFO")
    assert root.level == logging.INFO
    assert _managed_count() == 1


def test_configure_is_idempotent():
    ls.configure_logging(level="INFO")
    ls.configure_logging(level="INFO")
    assert _managed_count() == 1


def test_force_replaces_handlers():
    ls.configure_logging(level="INFO")
    ls.configure_logging(level="DEBUG", force=True)
    root = logging.getLogger()
    assert root.level == logging.DEBUG
    assert _managed_count() == 1


def test_level_name_and_int_equivalent():
    ls.configure_logging(level="WARNING", force=True)
    assert logging.getLogger().level == logging.WARNING
    ls.configure_logging(level=logging.WARNING, force=True)
    assert logging.getLogger().level == logging.WARNING


def test_unknown_level_falls_back_to_info():
    ls.configure_logging(level="NOTALEVEL", force=True)
    assert logging.getLogger().level == logging.INFO


def test_env_var_level(monkeypatch):
    monkeypatch.setenv("ITB_LOG_LEVEL", "ERROR")
    ls.configure_logging(force=True)
    assert logging.getLogger().level == logging.ERROR


def test_file_handler_written(tmp_path):
    log_file = tmp_path / "logs" / "app.log"
    ls.configure_logging(level="INFO", log_file=log_file, force=True)
    logging.getLogger("test").info("hello world")
    for h in logging.getLogger().handlers:
        h.flush()
    assert log_file.exists()
    assert "hello world" in log_file.read_text(encoding="utf-8")


def test_get_logger_autoconfigures():
    ls.reset_logging()
    log = ls.get_logger("mymod")
    assert log.name == "mymod"
    assert _managed_count() == 1
