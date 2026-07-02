"""Tests for configuration loading and validation."""

import pytest

from backend.core import config as cfg
from backend.core.exceptions import (
    ConfigParseError,
    ConfigValidationError,
)


def test_parse_config_text_basic():
    raw = cfg.parse_config_text('{ "symbol": "ETHUSDT", "freq": "1h" }')
    assert raw["symbol"] == "ETHUSDT"
    assert raw["freq"] == "1h"


def test_parse_config_text_rejects_non_object():
    with pytest.raises(ConfigParseError):
        cfg.parse_config_text("[1, 2, 3]")


def test_parse_config_text_rejects_bad_json():
    with pytest.raises(ConfigParseError):
        cfg.parse_config_text('{ "a": }')


def test_defaults_applied_on_empty_config():
    config = cfg.validate_config({})
    assert config.symbol == "BTCUSDT"
    assert config.freq == "1min"
    assert config.train is False  # PAPER/predict-only by default
    assert config.data_sources == []
    assert config.features_horizon == 10


def test_extra_keys_preserved():
    raw = {"symbol": "BTCUSDT", "my_custom_key": {"nested": 1}}
    config = cfg.validate_config(raw)
    dumped = config.to_dict()
    assert dumped["my_custom_key"] == {"nested": 1}


def test_negative_horizon_rejected():
    with pytest.raises(ConfigValidationError):
        cfg.validate_config({"label_horizon": -5})


def test_wrong_type_rejected():
    # freq must be a string; a list is a genuine mistake.
    with pytest.raises(ConfigValidationError):
        cfg.validate_config({"freq": ["1h"]})


def test_load_config_file_missing():
    with pytest.raises(ConfigParseError):
        cfg.load_config_file("does/not/exist.jsonc")


def test_load_config_roundtrip(tmp_path):
    p = tmp_path / "cfg.jsonc"
    p.write_text(
        """
        {
            // sample config
            "symbol": "BTCUSDT",
            "freq": "1h",
            "data_folder": "C:/DATA_ITB",  // windows path
            "feature_sets": [
                {"generator": "talib", "config": {"columns": ["close"]}},
            ],
        }
        """,
        encoding="utf-8",
    )
    raw = cfg.load_config(p)
    assert raw["symbol"] == "BTCUSDT"
    assert raw["data_folder"] == "C:/DATA_ITB"
    assert len(raw["feature_sets"]) == 1


def test_load_config_validates_by_default(tmp_path):
    p = tmp_path / "bad.jsonc"
    p.write_text('{ "label_horizon": -1 }', encoding="utf-8")
    with pytest.raises(ConfigValidationError):
        cfg.load_config(p)


def test_load_config_skip_validation(tmp_path):
    p = tmp_path / "bad.jsonc"
    p.write_text('{ "label_horizon": -1 }', encoding="utf-8")
    # With validation off, the (invalid) value passes through untouched.
    raw = cfg.load_config(p, validate=False)
    assert raw["label_horizon"] == -1
