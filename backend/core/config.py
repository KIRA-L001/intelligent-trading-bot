"""Typed configuration loading and validation.

This module replaces the fragile ``re.sub`` comment stripper in
``service/App.py`` with a string-aware JSONC parser (see :mod:`backend.core.jsonc`)
and adds an optional pydantic validation layer.

Design goals (backward compatibility first)
-------------------------------------------
* The public loader still returns a plain ``dict`` -- every existing call site
  that does ``config["symbol"]`` or ``config.get(...)`` keeps working.
* Validation is *permissive*: all fields are optional with defaults matching the
  legacy ``App.config`` defaults, and unknown keys are preserved (``extra="allow"``).
  This means existing, working config files continue to validate. Validation's
  job here is to catch genuine *type* mistakes early with a readable message,
  instead of a ``KeyError`` or ``TypeError`` surfacing deep inside the analyzer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.core import jsonc
from backend.core.exceptions import ConfigParseError, ConfigValidationError


class Config(BaseModel):
    """Validated view of the platform configuration.

    Only fields worth type-checking are declared explicitly; every other key in
    the source file is preserved via ``extra="allow"`` so nothing is lost and no
    existing configuration is rejected.
    """

    model_config = ConfigDict(extra="allow")

    # --- Mode ---
    # Default is offline/predict-only False; live/train is opt-in per the
    # project's "default mode = PAPER / explicit opt-in for live" constraint.
    train: bool = False

    # --- Venue & symbol ---
    venue: str | None = None
    symbol: str = "BTCUSDT"
    freq: str = "1min"
    description: str | None = None

    # --- File locations & naming conventions ---
    data_folder: str = "C:/DATA_ITB"
    model_folder: str = "MODELS"
    time_column: str = "timestamp"

    # --- Horizons & window sizes (must be non-negative) ---
    label_horizon: int = Field(default=0, ge=0)
    features_horizon: int = Field(default=10, ge=0)
    train_length: int = Field(default=0, ge=0)
    predict_length: int = Field(default=0, ge=0)
    append_overlap_records: int = Field(default=0, ge=0)

    # --- Pipeline stage definitions (lists of generator specs) ---
    data_sources: list[Any] = Field(default_factory=list)
    feature_sets: list[Any] = Field(default_factory=list)
    label_sets: list[Any] = Field(default_factory=list)
    train_features: list[Any] = Field(default_factory=list)
    labels: list[Any] = Field(default_factory=list)
    algorithms: list[Any] = Field(default_factory=list)
    train_feature_sets: list[Any] = Field(default_factory=list)
    signal_sets: list[Any] = Field(default_factory=list)
    output_sets: list[Any] = Field(default_factory=list)
    model_registry: list[Any] = Field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Return the configuration as a plain ``dict`` including extra keys."""
        return self.model_dump()


def parse_config_text(text: str) -> dict[str, Any]:
    """Parse JSONC configuration *text* into a dict.

    :param text: JSONC source text.
    :return: Parsed configuration dictionary.
    :raises ConfigParseError: If the text is not valid JSON/JSONC.
    """
    try:
        data = jsonc.loads(text)
    except Exception as exc:  # json.JSONDecodeError and any scanner edge case
        raise ConfigParseError(f"Failed to parse configuration text: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigParseError(
            f"Configuration must be a JSON object, got {type(data).__name__}"
        )
    return data


def load_config_file(path: str | Path) -> dict[str, Any]:
    """Read and parse a JSONC configuration file into a dict (no validation).

    :param path: Path to the configuration file.
    :return: Parsed configuration dictionary.
    :raises ConfigParseError: If the file is missing or cannot be parsed.
    """
    p = Path(path)
    if not p.is_file():
        raise ConfigParseError(f"Configuration file does not exist: {p}")
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigParseError(f"Cannot read configuration file {p}: {exc}") from exc
    return parse_config_text(text)


def validate_config(raw: dict[str, Any]) -> Config:
    """Validate a raw configuration dict against the :class:`Config` schema.

    :param raw: Raw configuration dictionary (e.g. from :func:`load_config_file`).
    :return: A validated :class:`Config` instance.
    :raises ConfigValidationError: If validation fails, with a readable message.
    """
    try:
        return Config.model_validate(raw)
    except ValidationError as exc:
        raise ConfigValidationError(
            f"Configuration validation failed:\n{exc}"
        ) from exc


def load_config(path: str | Path, *, validate: bool = True) -> dict[str, Any]:
    """Load, parse and (optionally) validate a configuration file.

    Returns a plain dict for backward compatibility with the legacy code that
    treats configuration as a dictionary.

    :param path: Path to the configuration file.
    :param validate: If True (default), validate against the schema and raise on
        type errors. If False, only parse.
    :return: The parsed configuration dictionary.
    :raises ConfigParseError: If the file cannot be parsed.
    :raises ConfigValidationError: If ``validate`` is True and validation fails.
    """
    raw = load_config_file(path)
    if validate:
        validate_config(raw)  # Raises on genuine type errors; result unused.
    return raw
