"""Integration test: legacy service.App.load_config uses the safe JSONC loader.

service.App imports pandas and the model store (joblib), so this test is skipped
in a minimal environment and runs in CI where the full stack is installed. It is
the end-to-end proof that the //-in-URL bug fix reaches the real entry point.
"""

import pytest

pytest.importorskip("pandas")
pytest.importorskip("joblib")


def test_load_config_preserves_urls(tmp_path, monkeypatch):
    from service import App as app_module

    # Point the loader's PACKAGE_ROOT at the tmp dir so a relative name resolves.
    monkeypatch.setattr(app_module, "PACKAGE_ROOT", tmp_path)

    cfg = tmp_path / "cfg.jsonc"
    cfg.write_text(
        """
        {
            // a comment
            "symbol": "BTCUSDT",
            "telegram_webhook": "https://api.telegram.org/bot123/sendMessage",
            "data_folder": "C:/DATA_ITB"  // windows path with no // corruption
        }
        """,
        encoding="utf-8",
    )

    app_module.load_config("cfg.jsonc")

    # The URL's // must survive (the old re.sub stripper truncated it here).
    assert (
        app_module.App.config["telegram_webhook"]
        == "https://api.telegram.org/bot123/sendMessage"
    )
    assert app_module.App.config["symbol"] == "BTCUSDT"
    assert app_module.App.config["data_folder"] == "C:/DATA_ITB"
