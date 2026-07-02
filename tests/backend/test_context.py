"""Tests for the AppContext dependency-injection container."""

from backend.core.context import AppContext, ServerState


def test_server_state_defaults_are_ok():
    s = ServerState()
    assert s.data_provider_problems_exist() is False
    assert s.problems_exist() is False


def test_server_state_error_flags():
    s = ServerState(error_status="network down")
    assert s.data_provider_problems_exist() is True
    assert s.problems_exist() is True


def test_server_state_account_problem_not_data_problem():
    s = ServerState(account_status="insufficient funds")
    assert s.data_provider_problems_exist() is False
    assert s.problems_exist() is True


def test_context_from_dict_accessors():
    ctx = AppContext(config={"symbol": "ETHUSDT", "freq": "1h", "train": True})
    assert ctx.symbol == "ETHUSDT"
    assert ctx.freq == "1h"
    assert ctx.is_train is True
    assert ctx.get("missing", "fallback") == "fallback"


def test_context_defaults():
    ctx = AppContext()
    assert ctx.config == {}
    assert ctx.symbol == ""
    assert ctx.is_train is False
    assert isinstance(ctx.state, ServerState)
    assert ctx.model_store is None


def test_from_config_file(tmp_path):
    p = tmp_path / "c.jsonc"
    p.write_text('{ "symbol": "BTCUSDT", "freq": "1min" }', encoding="utf-8")
    ctx = AppContext.from_config_file(str(p))
    assert ctx.symbol == "BTCUSDT"
    assert ctx.freq == "1min"


def test_independent_contexts_do_not_share_state():
    a = AppContext(config={"symbol": "A"})
    b = AppContext(config={"symbol": "B"})
    a.state.status = "BOUGHT"
    assert b.state.status is None  # No shared mutable default.
