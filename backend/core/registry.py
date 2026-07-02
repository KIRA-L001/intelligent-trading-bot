"""A small generic plugin registry.

Purpose
-------
The legacy code selects feature generators, label generators, signal
generators, algorithms, venues and notifiers with long ``if/elif`` chains keyed
on a name string (see ``common/generators.py`` and ``inputs/__init__.py``).
Adding a new plugin means editing those core files -- a direct violation of the
open/closed principle and the project's "everything is a plugin" goal (P3).

This :class:`Registry` replaces those chains with an extensible name -> object
mapping. Objects can be registered eagerly, via a decorator, or lazily (a
zero-argument factory that imports the heavy implementation only when first
requested). Lazy registration is what lets the plugin *catalog* be imported in
a minimal environment without pulling in ta-lib / tensorflow / lightgbm.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from backend.core.exceptions import (
    DuplicateRegistrationError,
    UnknownPluginError,
)


class Registry[T]:
    """A named collection of plugins of a common type.

    :param name: Human-readable name used in error messages (e.g. ``"feature
        generator"``).
    """

    def __init__(self, name: str) -> None:
        self._name = name
        self._items: dict[str, T] = {}
        self._factories: dict[str, Callable[[], T]] = {}
        self._aliases: dict[str, str] = {}

    @property
    def name(self) -> str:
        """The registry's descriptive name."""
        return self._name

    # --- Registration ---

    def register(
        self,
        key: str,
        obj: T | None = None,
        *,
        aliases: tuple[str, ...] = (),
        override: bool = False,
    ) -> Callable[[T], T] | T:
        """Register *obj* under *key*, or act as a decorator when *obj* is None.

        Eager::

            registry.register("talib", talib_generator)

        Decorator::

            @registry.register("talib")
            def talib_generator(...): ...

        :param key: The unique lookup name.
        :param obj: The object to register; if None, a decorator is returned.
        :param aliases: Additional names that resolve to the same object.
        :param override: Allow replacing an existing registration.
        :raises DuplicateRegistrationError: If *key* exists and ``override`` is
            False.
        :return: The registered object (eager) or a decorator (deferred).
        """
        if obj is None:

            def _decorator(target: T) -> T:
                self._store(key, target, aliases=aliases, override=override)
                return target

            return _decorator

        self._store(key, obj, aliases=aliases, override=override)
        return obj

    def register_lazy(
        self,
        key: str,
        factory: Callable[[], T],
        *,
        aliases: tuple[str, ...] = (),
        override: bool = False,
    ) -> None:
        """Register a zero-argument *factory* that builds the plugin on demand.

        The factory is not called until :meth:`get` first requests *key*, so a
        plugin whose implementation imports heavy dependencies stays cheap to
        register.

        :param key: The unique lookup name.
        :param factory: Callable returning the plugin object.
        :param aliases: Additional names resolving to the same plugin.
        :param override: Allow replacing an existing registration.
        :raises DuplicateRegistrationError: If *key* exists and ``override`` is
            False.
        """
        self._check_duplicate(key, override)
        self._factories[key] = factory
        self._items.pop(key, None)  # Drop any eager value being overridden.
        for alias in aliases:
            self._register_alias(alias, key, override)

    def _store(
        self,
        key: str,
        obj: T,
        *,
        aliases: tuple[str, ...],
        override: bool,
    ) -> None:
        self._check_duplicate(key, override)
        self._items[key] = obj
        self._factories.pop(key, None)
        for alias in aliases:
            self._register_alias(alias, key, override)

    def _register_alias(self, alias: str, target: str, override: bool) -> None:
        if not override and (alias in self._aliases or self._has_primary(alias)):
            raise DuplicateRegistrationError(
                f"Alias '{alias}' already registered in {self._name} registry"
            )
        self._aliases[alias] = target

    def _has_primary(self, key: str) -> bool:
        return key in self._items or key in self._factories

    def _check_duplicate(self, key: str, override: bool) -> None:
        if not override and self._has_primary(key):
            raise DuplicateRegistrationError(
                f"'{key}' already registered in {self._name} registry"
            )

    # --- Lookup ---

    def _resolve_key(self, key: str) -> str:
        return self._aliases.get(key, key)

    def get(self, key: str) -> T:
        """Return the plugin registered under *key* (resolving aliases).

        A lazily-registered plugin is instantiated on first access and cached.

        :param key: The lookup name or alias.
        :raises UnknownPluginError: If no plugin is registered under *key*.
        """
        resolved = self._resolve_key(key)
        if resolved in self._items:
            return self._items[resolved]
        if resolved in self._factories:
            obj = self._factories[resolved]()
            self._items[resolved] = obj  # Cache the built instance.
            return obj
        raise UnknownPluginError(
            f"Unknown {self._name} '{key}'. Available: {sorted(self.names())}"
        )

    def contains(self, key: str) -> bool:
        """Return True if *key* (or an alias) is registered."""
        resolved = self._resolve_key(key)
        return resolved in self._items or resolved in self._factories

    __contains__ = contains

    def names(self) -> list[str]:
        """Return the registered primary names (excluding aliases)."""
        return list(self._items.keys() | self._factories.keys())

    def aliases(self) -> dict[str, str]:
        """Return a copy of the alias -> primary-name mapping."""
        return dict(self._aliases)

    def unregister(self, key: str) -> None:
        """Remove a plugin and any aliases pointing at it.

        :param key: Primary name to remove.
        :raises UnknownPluginError: If *key* is not a registered primary name.
        """
        if not self._has_primary(key):
            raise UnknownPluginError(
                f"Cannot unregister unknown {self._name} '{key}'"
            )
        self._items.pop(key, None)
        self._factories.pop(key, None)
        for alias, target in list(self._aliases.items()):
            if target == key:
                del self._aliases[alias]

    def __iter__(self) -> Iterator[str]:
        return iter(self.names())

    def __len__(self) -> int:
        return len(self.names())

    def __repr__(self) -> str:
        return f"Registry({self._name!r}, {len(self)} plugins)"
