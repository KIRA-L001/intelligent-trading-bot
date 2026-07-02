"""Domain exception hierarchy for the platform.

A small, explicit hierarchy replaces the codebase's habit of catching bare
``Exception`` and returning sentinel integers. Callers can catch the specific
error they care about, and the base ``PlatformError`` lets top-level handlers
catch everything the platform raises without swallowing unrelated bugs.
"""

from __future__ import annotations


class PlatformError(Exception):
    """Base class for all errors raised deliberately by the platform."""


class ConfigError(PlatformError):
    """Raised when configuration cannot be loaded, parsed or validated."""


class ConfigParseError(ConfigError):
    """Raised when a configuration file cannot be parsed (bad JSON/JSONC)."""


class ConfigValidationError(ConfigError):
    """Raised when a parsed configuration fails schema validation."""


class RegistryError(PlatformError):
    """Base class for plugin-registry errors."""


class DuplicateRegistrationError(RegistryError):
    """Raised when a name is registered twice in the same registry."""


class UnknownPluginError(RegistryError):
    """Raised when a requested plugin name is not present in a registry."""


class ModelError(PlatformError):
    """Base class for model-lifecycle errors (train/predict/save/load)."""


class ModelNotFoundError(ModelError):
    """Raised when a requested model cannot be found in the model store."""
