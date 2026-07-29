"""Reference fingerprint storage and lookup.

References are the ground-truth fingerprints against which live endpoints are
compared. They are plain JSON files (version-friendly, diffable) living in a
directory (default ``./refs``). This module provides load/save helpers, a
best-effort auto-lookup by model name (v1.1 feature), and converters for the
external Zenodo dataset format.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Optional

from .engine import Fingerprint

__all__ = [
    "save_reference",
    "load_reference",
    "load_reference_by_model",
    "default_reference_path",
    "reference_filename",
    "zenodo_to_fingerprints",
]

# Canonical reference directory (relative to CWD by default).
DEFAULT_REFS_DIR = "refs"


def reference_filename(model: str) -> str:
    """Convert a model id into a filesystem-safe reference filename."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", model.strip()).strip("-")
    return f"{safe or 'model'}.json"


def default_reference_path(model: str, refs_dir: str | os.PathLike = DEFAULT_REFS_DIR) -> Path:
    return Path(refs_dir) / reference_filename(model)


def save_reference(
    fingerprint: Fingerprint,
    out: str | os.PathLike,
    *,
    indent: int = 2,
) -> Path:
    """Write a fingerprint to ``out`` as JSON. Returns the resolved path."""
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(fingerprint.to_dict(), indent=indent, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    return path


def load_reference(path: str | os.PathLike) -> Fingerprint:
    """Load a reference fingerprint from a JSON file."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Reference file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in reference {p}: {exc}") from exc
    return Fingerprint.from_dict(data)


def load_reference_by_model(
    model: str,
    refs_dir: str | os.PathLike = DEFAULT_REFS_DIR,
) -> Optional[Fingerprint]:
    """Auto-lookup a reference for ``model`` in ``refs_dir`` (v1.1 feature).

    Tries the canonical filename first, then falls back to scanning the
    directory for a JSON whose ``model`` field matches. Returns ``None`` if
    nothing matches.
    """
    refs_dir = Path(refs_dir)
    if not refs_dir.is_dir():
        return None

    # 1. Canonical filename.
    direct = refs_dir / reference_filename(model)
    if direct.exists():
        try:
            return load_reference(direct)
        except (ValueError, OSError):
            pass

    # 2. Scan by model field (case-insensitive, exact).
    target = model.strip().lower()
    for candidate in sorted(refs_dir.glob("*.json")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if str(data.get("model", "")).strip().lower() == target:
            return Fingerprint.from_dict(data)
    return None


# Zenodo dataset conversion --------------------------------------------------
#
# The public Zenodo dataset (176 models x 15 tasks x 4 languages, CC-BY-4.0)
# is the secondary reference source. Its on-disk layout varies by record; the
# downloader script emits a normalized intermediate form, and this function
# turns that intermediate form into our Fingerprint objects.
#
# Expected intermediate format (one JSON per language/model, produced by
# scripts/download_zenodo.py):
#
#   {
#     "model": "gpt-4o-2024-08-06",
#     "source": "zenodo:record_id",
#     "language": "en",
#     "task_distributions": {
#       "random_number_1_100": {"47": 12, "42": 5, ...},
#       "random_color":        {"blue": 8, "red": 3, ...},
#       ...
#     }
#   }

# Mapping from common Zenodo task names to our internal probe ids.
ZENODO_TASK_MAP: dict[str, str] = {
    "random_number_1_100": "num100",
    "random_number_1_1000": "num1000",
    "num_1_100": "num100",
    "num_1_1000": "num1000",
    "random_color": "color",
    "color": "color",
    "coin_flip": "coin",
    "coin": "coin",
    "random_letter": "letter",
    "letter": "letter",
    "weekday": "weekday",
    "random_weekday": "weekday",
    "month": "month",
    "random_month": "month",
    "dice_roll": "dice",
    "dice": "dice",
    "die_roll": "dice",
}


def zenodo_to_fingerprints(
    intermediate_path: str | os.PathLike,
    *,
    language: str = "en",
) -> list[Fingerprint]:
    """Convert a Zenodo intermediate JSON into one or more Fingerprints.

    Only English (``language="en"``) single-token tasks are mapped by default,
    matching the spec limitation. Returns one Fingerprint per model found.
    """
    data = json.loads(Path(intermediate_path).read_text(encoding="utf-8"))
    records = data if isinstance(data, list) else [data]

    fingerprints: list[Fingerprint] = []
    for record in records:
        if str(record.get("language", "en")).lower() != language.lower():
            continue
        distributions: dict[str, dict[str, int]] = {}
        total_samples = 0
        for task, dist in (record.get("task_distributions") or {}).items():
            probe_id = ZENODO_TASK_MAP.get(task)
            if probe_id is None:
                # Try a fuzzy match (contains heuristic).
                key = task.lower()
                probe_id = next(
                    (pid for t, pid in ZENODO_TASK_MAP.items() if t in key),
                    None,
                )
            if probe_id is None:
                continue
            int_dist = {str(k): int(v) for k, v in dist.items() if v}
            if int_dist:
                distributions[probe_id] = int_dist
                total_samples = max(total_samples, sum(int_dist.values()))
        if not distributions:
            continue
        fingerprints.append(
            Fingerprint(
                model=record.get("model", "unknown"),
                base_url="zenodo",
                distributions=distributions,
                samples=total_samples,
                temperature=1.0,
                max_tokens=16,
                probes=list(distributions.keys()),
                created_at=str(record.get("source", "zenodo")),
                notes=f"Converted from Zenodo ({language}). License: CC-BY-4.0.",
            )
        )
    return fingerprints
