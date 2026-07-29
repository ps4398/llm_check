"""JSON report serialization.

The on-stdout JSON shape is fixed by the product spec (section 5). This module
owns that contract so the output is stable across CLI versions.
"""

from __future__ import annotations

import json
from typing import Any

from .engine import VerificationResult

__all__ = ["render_json", "render_audit_summary"]


def render_json(result: VerificationResult, *, indent: int = 2) -> str:
    """Render a single verification result as a JSON string (spec §5 shape).

    The on-stdout contract is intentionally **compact**: it carries the
    verdict and forensics, but not the per-sample raw payloads or the live
    distributions (those go to the history DB / full report instead). This
    keeps machine-parseable output small and stable across versions.
    """
    return json.dumps(
        result.to_dict(include_samples_raw=False, include_distributions=False),
        indent=indent,
        ensure_ascii=False,
        sort_keys=False,
    )


def render_audit_summary(results: list[VerificationResult]) -> dict[str, Any]:
    """Aggregate a batch audit into a summary object.

    Returns a dict with per-model rows plus ``match``/``uncertain``/``mismatch``
    tallies — the "4/66 MATCH" style headline from spec section 6.3.
    """
    rows = []
    counts = {"MATCH": 0, "UNCERTAIN": 0, "MISMATCH": 0}
    for r in results:
        verdict = r.verdict
        counts[verdict] = counts.get(verdict, 0) + 1
        rows.append({
            "model": r.model,
            "verdict": verdict,
            "jsd_mean": round(r.jsd_mean, 3),
            "warnings": len(r.warnings),
            "reference_model": r.reference_model,
        })
    total = len(results)
    return {
        "total": total,
        "match": counts["MATCH"],
        "uncertain": counts["UNCERTAIN"],
        "mismatch": counts["MISMATCH"],
        "rows": rows,
    }
