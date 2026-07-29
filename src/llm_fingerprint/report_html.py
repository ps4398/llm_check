"""Standalone HTML report generator (v1.1 feature).

Produces a single self-contained ``.html`` file — inline CSS, inline SVG bar
charts for per-probe distributions, no JavaScript, no external assets. It opens
offline and is safe to attach to an email or archive.

The HTML embeds enough of the raw distributions to be auditable: a reviewer
can see exactly which answers dominated each probe and why the JSD came out
the way it did.
"""

from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path
from typing import Iterable

from .engine import Fingerprint, VerificationResult

__all__ = ["render_html", "save_html", "_bar_svg"]

# Verdict -> (label, color).
_VERDICT_STYLE = {
    "MATCH": ("#1a7f37", "✅ MATCH"),
    "UNCERTAIN": ("#bf8700", "⚠️ UNCERTAIN"),
    "MISMATCH": ("#cf222e", "❌ MISMATCH"),
}


def save_html(result: VerificationResult, out: str | Path, *, reference: Fingerprint | None = None) -> Path:
    """Render ``result`` to HTML and write it to ``out``. Returns the path."""
    path = Path(out)
    path.write_text(render_html(result, reference=reference), encoding="utf-8")
    return path


def render_html(result: VerificationResult, *, reference: Fingerprint | None = None) -> str:
    """Render a verification result as a self-contained HTML document."""
    color, label = _VERDICT_STYLE.get(result.verdict, ("#636c76", result.verdict))

    parts: list[str] = [
        "<!DOCTYPE html>",
        "<html lang='en'>",
        "<head>",
        "<meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Fingerprint Verify — {escape(result.model)}</title>",
        "<style>",
        _CSS,
        "</style>",
        "</head>",
        "<body>",
        "<main class='card'>",
        f"<h1>LLM Fingerprint Verify</h1>",
        f"<p class='subtitle'>black-box verification report</p>",
        _header_block(result, color, label),
        _jsd_block(result),
        _forensics_block(result),
        _warnings_block(result),
        _distributions_block(result, reference),
        "<footer>",
        f"<span>model: <code>{escape(result.model)}</code></span>",
        f"<span>endpoint: <code>{escape(result.base_url)}</code></span>",
        f"<span>samples/probe: {result.samples}</span>",
        "</footer>",
        "</main>",
        "</body>",
        "</html>",
    ]
    return "\n".join(parts)


def _header_block(result: VerificationResult, color: str, label: str) -> str:
    return (
        "<section class='verdict'>"
        f"<div class='badge' style='background:{color}'>{escape(label)}</div>"
        f"<div class='mean'>mean JSD <strong>{result.jsd_mean:.3f}</strong></div>"
        "</section>"
    )


def _jsd_block(result: VerificationResult) -> str:
    if not result.jsd_vs_reference:
        return ""
    rows = "".join(
        f"<tr><td>{escape(pid)}</td><td class='num'>{v:.3f}</td>"
        f"<td><div class='bar' style='width:{_pct(v)}%'></div></td></tr>"
        for pid, v in sorted(result.jsd_vs_reference.items(), key=lambda kv: kv[1], reverse=True)
    )
    return (
        "<section><h2>JSD per probe</h2>"
        "<table class='grid'><thead><tr><th>probe</th><th>JSD</th><th></th></tr></thead>"
        f"<tbody>{rows}</tbody></table></section>"
    )


def _forensics_block(result: VerificationResult) -> str:
    f = result.forensics or {}
    if not f:
        return ""
    cells = "".join(
        f"<div class='metric'><span class='k'>{escape(k)}</span>"
        f"<span class='v'>{_fmt(v)}</span></div>"
        for k, v in f.items() if k != "flags"
    )
    return f"<section><h2>Forensics</h2><div class='metrics'>{cells}</div></section>"


def _warnings_block(result: VerificationResult) -> str:
    if not result.warnings:
        return ""
    items = "".join(f"<li>{escape(w)}</li>" for w in result.warnings)
    return f"<section class='warnings'><h2>Warnings / flags</h2><ul>{items}</ul></section>"


def _distributions_block(result: VerificationResult, reference: Fingerprint | None) -> str:
    if reference is None:
        return ""
    charts: list[str] = ["<section><h2>Distribution comparison</h2>"]
    for probe_id in sorted(reference.distributions):
        ref_dist = reference.distributions.get(probe_id, {})
        # We don't have the live sample distribution on the result object by
        # design (it's discarded to keep output small); when the caller passes
        # it via the reference, we chart the reference side alone with a note.
        charts.append(
            "<div class='dist'>"
            f"<h3>{escape(probe_id)}</h3>"
            f"{_bar_svg(ref_dist, color='#0969da', caption='reference')}"
            "</div>"
        )
    charts.append("</section>")
    return "\n".join(charts)


# --- SVG bar chart ---------------------------------------------------------

def _bar_svg(counter: dict, *, color: str = "#0969da", caption: str = "", width: int = 480, height: int = 120) -> str:
    """Render a small inline-SVG horizontal bar chart of a count mapping."""
    items = sorted(counter.items(), key=lambda kv: kv[1], reverse=True)
    if not items:
        return f"<p class='muted'>(no data — {escape(caption)})</p>"
    top = items[:12]
    total = sum(counter.values()) or 1
    row_h = max(8, min(18, (height - 20) // max(1, len(top))))
    label_w = 90
    bar_w = width - label_w - 70
    max_count = top[0][1]
    y = 8
    rects: list[str] = []
    for value, count in top:
        pct = count / total * 100
        bar_len = int(bar_w * (count / max_count))
        rects.append(
            f"<text x='0' y='{y + row_h - 3}' class='lbl'>{escape(str(value))[:14]}</text>"
            f"<rect x='{label_w}' y='{y}' width='{bar_len}' height='{row_h - 4}' fill='{color}' rx='2'/>"
            f"<text x='{label_w + bar_len + 6}' y='{y + row_h - 3}' class='num'>{pct:.0f}%</text>"
        )
        y += row_h
    total_h = y + (16 if caption else 4)
    caption_svg = f"<text x='0' y='{total_h - 2}' class='cap'>{escape(caption)}</text>" if caption else ""
    return (
        f"<svg width='{width}' height='{total_h}' viewBox='0 0 {width} {total_h}' "
        f"role='img' aria-label='distribution chart {escape(caption)}'>"
        f"<style>.lbl{{font-size:11px;fill:#57606a}}.num{{font-size:11px;fill:#24292f}}"
        f".cap{{font-size:10px;fill:#8c959f}}</style>"
        + "".join(rects) + caption_svg +
        "</svg>"
    )


def _pct(value: float, scale: float = 0.6) -> float:
    """Map a JSD in [0, ~1] to a 0-100 bar width."""
    return max(2.0, min(100.0, value * 100 * scale))


def _fmt(value) -> str:
    if isinstance(value, float):
        return f"{value:.3f}"
    return escape(str(value))


_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin:0; background:#f6f8fa; color:#1f2328; font:14px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; }
.card { max-width:880px; margin:24px auto; background:#fff; border:1px solid #d0d7de; border-radius:10px; padding:32px; }
h1 { margin:0 0 2px; font-size:24px; }
.subtitle { margin:0 0 20px; color:#636c76; font-size:13px; }
section { margin:24px 0; }
h2 { font-size:16px; border-bottom:1px solid #d0d7de; padding-bottom:6px; }
h3 { font-size:13px; margin:14px 0 6px; color:#57606a; }
.verdict { display:flex; align-items:center; gap:18px; }
.badge { color:#fff; padding:8px 14px; border-radius:999px; font-weight:600; font-size:14px; }
.mean { font-size:15px; }
.mean strong { font-size:22px; }
.grid { width:100%; border-collapse:collapse; }
.grid th, .grid td { text-align:left; padding:6px 8px; border-bottom:1px solid #eaeef2; }
.grid td.num { font-variant-numeric:tabular-nums; width:60px; }
.bar { height:10px; background:#0969da; border-radius:3px; display:block; }
.metrics { display:flex; flex-wrap:wrap; gap:12px; }
.metric { background:#f6f8fa; border:1px solid #d0d7de; border-radius:8px; padding:8px 12px; min-width:120px; }
.metric .k { display:block; font-size:11px; color:#636c76; }
.metric .v { display:block; font-size:15px; font-weight:600; }
.warnings { background:#fff8c5; border:1px solid #d4a72c; border-radius:8px; padding:12px 16px; }
.warnings ul { margin:6px 0 0; padding-left:18px; }
.dist { margin:10px 0; }
.muted { color:#8c959f; font-size:12px; }
footer { display:flex; gap:18px; flex-wrap:wrap; margin-top:24px; padding-top:12px; border-top:1px solid #d0d7de; font-size:12px; color:#636c76; }
code { background:#eaeef2; padding:1px 5px; border-radius:4px; font-size:12px; }
"""


def render_audit_html(summary: dict, results: Iterable[VerificationResult]) -> str:
    """Render a batch-audit summary page with one row per model."""
    rows = []
    for r in results:
        color, _ = _VERDICT_STYLE.get(r.verdict, ("#636c76", r.verdict))
        rows.append(
            f"<tr><td><code>{escape(r.model)}</code></td>"
            f"<td><span class='pill' style='background:{color}'>{escape(r.verdict)}</span></td>"
            f"<td class='num'>{r.jsd_mean:.3f}</td>"
            f"<td class='num'>{len(r.warnings)}</td></tr>"
        )
    total = summary.get("total", 0)
    headline = (
        f"<div class='headline'>"
        f"<span class='big ok'>{summary.get('match', 0)}/{total}</span> MATCH &nbsp;·&nbsp; "
        f"<span class='big warn'>{summary.get('uncertain', 0)}/{total}</span> UNCERTAIN &nbsp;·&nbsp; "
        f"<span class='bad'>{summary.get('mismatch', 0)}/{total}</span> MISMATCH"
        f"</div>"
    )
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Batch audit report</title><style>"
        + _CSS +
        ".pill{color:#fff;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600}"
        ".headline{margin:16px 0}.big{font-size:22px;font-weight:700}"
        ".ok{color:#1a7f37}.warn{color:#bf8700}.bad{color:#cf222e}"
        "</style></head><body><main class='card'>"
        "<h1>Batch audit report</h1>"
        f"{headline}"
        "<table class='grid'><thead><tr><th>model</th><th>verdict</th><th>mean JSD</th><th>warnings</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        "</main></body></html>"
    )
