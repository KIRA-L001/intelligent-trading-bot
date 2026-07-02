"""Self-contained HTML report generation for backtest results.

Produces a single standalone HTML file (no external CSS/JS, no template engine)
with a metrics summary table and an inline SVG equity curve. Standalone output
means the report opens anywhere and can be attached to notifications or archived.
"""

from __future__ import annotations

import html
from typing import TYPE_CHECKING

from backend.backtesting.metrics import PerformanceMetrics

if TYPE_CHECKING:
    from backend.backtesting.engine import BacktestResult

# Metrics formatted as percentages vs. plain numbers.
_PERCENT_FIELDS = {
    "total_return",
    "annualized_return",
    "volatility",
    "max_drawdown",
    "win_rate",
}


def _fmt(name: str, value: float) -> str:
    if name in _PERCENT_FIELDS:
        return f"{value * 100:.2f}%"
    if value == float("inf"):
        return "∞"
    return f"{value:,.4g}"


def _equity_svg(equity: list[float], width: int = 720, height: int = 240) -> str:
    """Render the equity curve as an inline SVG polyline."""
    if len(equity) < 2:
        return f'<svg width="{width}" height="{height}"></svg>'
    lo, hi = min(equity), max(equity)
    span = (hi - lo) or 1.0
    pad = 10
    n = len(equity)
    points = []
    for i, v in enumerate(equity):
        x = pad + (width - 2 * pad) * i / (n - 1)
        y = height - pad - (height - 2 * pad) * (v - lo) / span
        points.append(f"{x:.1f},{y:.1f}")
    polyline = " ".join(points)
    return (
        f'<svg width="{width}" height="{height}" '
        f'style="background:#0f1420;border-radius:8px">'
        f'<polyline fill="none" stroke="#4f8cff" stroke-width="2" '
        f'points="{polyline}" />'
        f"</svg>"
    )


def _metrics_table(metrics: PerformanceMetrics) -> str:
    rows = []
    for name, value in metrics.to_dict().items():
        label = html.escape(name.replace("_", " ").title())
        rows.append(
            f"<tr><td>{label}</td><td style='text-align:right'>"
            f"{html.escape(_fmt(name, value))}</td></tr>"
        )
    return (
        "<table style='border-collapse:collapse;width:100%'>"
        + "".join(rows)
        + "</table>"
    )


def render_html_report(result: BacktestResult, *, title: str = "Backtest Report") -> str:
    """Render a standalone HTML report for a :class:`BacktestResult`.

    :param result: The backtest result to render.
    :param title: Page/report title.
    :return: A complete HTML document as a string.
    """
    safe_title = html.escape(title)
    svg = _equity_svg(result.equity_curve)
    table = _metrics_table(result.metrics)
    orders_line = (
        f"{result.num_orders} orders submitted, {result.num_rejected} rejected by risk"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
  body {{ font-family: system-ui, sans-serif; background:#0b0e14; color:#e6e6e6;
         margin:0; padding:24px; }}
  h1 {{ font-size:20px; margin:0 0 4px; }}
  .sub {{ color:#8b94a7; font-size:13px; margin-bottom:20px; }}
  .card {{ background:#141a26; border:1px solid #232b3a; border-radius:12px;
           padding:18px; margin-bottom:18px; }}
  td {{ padding:6px 8px; border-bottom:1px solid #232b3a; font-size:14px; }}
</style>
</head>
<body>
  <h1>{safe_title}</h1>
  <div class="sub">{html.escape(orders_line)}</div>
  <div class="card"><h3 style="margin-top:0">Equity Curve</h3>{svg}</div>
  <div class="card"><h3 style="margin-top:0">Performance Metrics</h3>{table}</div>
</body>
</html>"""


def write_html_report(result: BacktestResult, path: str, *, title: str = "Backtest Report") -> None:
    """Write the HTML report to *path*."""
    from pathlib import Path

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_html_report(result, title=title), encoding="utf-8")
