"""Tests for the HTML backtest report generator."""

from backend.backtesting import Backtest, Bar
from backend.backtesting.report import render_html_report, write_html_report
from backend.domain import Side
from backend.paper_trading import ExecutionConfig


def _result():
    def strategy(ctx):
        if ctx.index == 0:
            return [ctx.broker.make_order("BTCUSDT", Side.BUY, 1)]
        if ctx.index == 3:
            return [ctx.broker.make_order("BTCUSDT", Side.SELL, 1)]
        return None

    bars = [
        Bar(timestamp=i, open=p, high=p, low=p, close=p, symbol="BTCUSDT")
        for i, p in enumerate([100, 110, 105, 120])
    ]
    return Backtest(
        strategy, initial_cash=1000, execution=ExecutionConfig(fee_rate=0, slippage_rate=0)
    ).run(bars)


def test_render_html_is_standalone_document():
    html_str = render_html_report(_result(), title="My Backtest")
    assert html_str.startswith("<!DOCTYPE html>")
    assert "My Backtest" in html_str
    assert "<svg" in html_str  # inline equity curve
    assert "Performance Metrics" in html_str
    # No external resources.
    assert "http://" not in html_str and "https://" not in html_str


def test_title_is_html_escaped():
    html_str = render_html_report(_result(), title="<script>alert(1)</script>")
    assert "<script>alert(1)</script>" not in html_str
    assert "&lt;script&gt;" in html_str


def test_write_html_report(tmp_path):
    path = tmp_path / "reports" / "bt.html"
    write_html_report(_result(), str(path), title="File Report")
    assert path.exists()
    content = path.read_text(encoding="utf-8")
    assert "File Report" in content
