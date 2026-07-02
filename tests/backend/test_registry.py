"""Tests for the generic plugin Registry."""

import pytest

from backend.core.exceptions import (
    DuplicateRegistrationError,
    UnknownPluginError,
)
from backend.core.registry import Registry


def test_eager_register_and_get():
    r: Registry[int] = Registry("thing")
    r.register("a", 1)
    assert r.get("a") == 1
    assert "a" in r
    assert r.contains("a")


def test_decorator_register():
    r: Registry = Registry("fn")

    @r.register("double")
    def double(x):
        return x * 2

    assert r.get("double")(5) == 10


def test_duplicate_raises():
    r: Registry[int] = Registry("thing")
    r.register("a", 1)
    with pytest.raises(DuplicateRegistrationError):
        r.register("a", 2)


def test_override_allowed():
    r: Registry[int] = Registry("thing")
    r.register("a", 1)
    r.register("a", 2, override=True)
    assert r.get("a") == 2


def test_unknown_raises():
    r: Registry[int] = Registry("thing")
    with pytest.raises(UnknownPluginError):
        r.get("missing")


def test_aliases():
    r: Registry[str] = Registry("thing")
    r.register("primary", "value", aliases=("alt", "alias2"))
    assert r.get("alt") == "value"
    assert r.get("alias2") == "value"
    assert r.contains("alt")
    assert r.aliases() == {"alt": "primary", "alias2": "primary"}
    # Aliases are not counted as primary names.
    assert set(r.names()) == {"primary"}


def test_lazy_factory_not_called_until_get():
    r: Registry[str] = Registry("thing")
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        return "built"

    r.register_lazy("lazy", factory)
    assert calls["n"] == 0  # Not built on registration.
    assert "lazy" in r  # contains() does not build it.
    assert calls["n"] == 0

    assert r.get("lazy") == "built"
    assert calls["n"] == 1
    r.get("lazy")  # Cached; factory not called again.
    assert calls["n"] == 1


def test_unregister_removes_aliases():
    r: Registry[int] = Registry("thing")
    r.register("a", 1, aliases=("x",))
    r.unregister("a")
    assert "a" not in r
    assert "x" not in r


def test_unregister_unknown_raises():
    r: Registry[int] = Registry("thing")
    with pytest.raises(UnknownPluginError):
        r.unregister("nope")


def test_len_and_iter():
    r: Registry[int] = Registry("thing")
    r.register("a", 1)
    r.register_lazy("b", lambda: 2)
    assert len(r) == 2
    assert set(iter(r)) == {"a", "b"}


def test_duplicate_alias_raises():
    r: Registry[int] = Registry("thing")
    r.register("a", 1, aliases=("shared",))
    with pytest.raises(DuplicateRegistrationError):
        r.register("b", 2, aliases=("shared",))
