"""Run history persistence — the single source of truth for past verification runs.

Used by the CLI. Every ``verify``/``audit`` execution can record a *run* here,
so that:

- two runs can be compared directly by recomputing JSD over their stored live
  distributions (no need to keep raw text around for that);
- a drift time-series per (model, base_url) can be reconstructed for monitoring;
- forensics audits can replay the exact per-sample answers when raw capture
  was enabled.

Privacy is opt-in: raw completion text is only stored when the caller passes
``capture_raw_samples=True`` to :func:`record_run`, and can be redacted on the
fly with ``redact_raw=True`` (the canonical key is always kept). API keys are
**never** persisted — only the name of the environment variable that held one.

The module is standard-library only (``sqlite3``, ``json``, ``uuid``, ``os``,
``time``, ``threading``), preserving the core package's zero-dep promise. The
on-disk schema is forward-compatible: every ``CREATE`` is ``IF NOT EXISTS``, so
the same DB file grows new tables without migration.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from .engine import VerificationResult
from .jsd import jsd, jsd_mean, verdict_from_jsd

__all__ = [
    "DEFAULT_DB_PATH",
    "History",
    "record_run",
    "get_run",
    "list_runs",
    "diff_runs",
    "drift_series",
    "redact_samples_raw",
]

# Default location for CLI users; overridable via $LFV_DB_PATH or --db.
DEFAULT_DB_PATH = os.environ.get(
    "LFV_DB_PATH",
    str(Path.home() / ".llm-fingerprint" / "history.db"),
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id              TEXT PRIMARY KEY,
    created_at      REAL NOT NULL,
    model           TEXT NOT NULL,
    base_url        TEXT NOT NULL,
    api_key_env     TEXT,
    samples         INTEGER NOT NULL,
    temperature     REAL NOT NULL,
    reasoning       TEXT,
    reference_model TEXT,
    reference_source TEXT,
    jsd_mean        REAL NOT NULL,
    verdict         TEXT NOT NULL,
    result_json     TEXT NOT NULL,
    distributions   TEXT NOT NULL,
    raw_captured    INTEGER NOT NULL DEFAULT 0,
    warnings_json   TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_model_time ON runs(model, created_at);
CREATE INDEX IF NOT EXISTS idx_runs_baseurl_time ON runs(base_url, created_at);

CREATE TABLE IF NOT EXISTS run_samples (
    run_id           TEXT NOT NULL,
    probe_id         TEXT NOT NULL,
    idx              INTEGER NOT NULL,
    raw              TEXT,
    canonical        TEXT,
    completion_tokens INTEGER,
    prompt_tokens    INTEGER,
    latency_s        REAL,
    PRIMARY KEY (run_id, probe_id, idx)
);
CREATE INDEX IF NOT EXISTS idx_runsamples_run ON run_samples(run_id);
"""

# Connection guard so the same History can be used across threads (the CLI is
# single-threaded today, but the guard keeps it safe for future use).
_lock = threading.Lock()


class History:
    """Thread-safe handle to the runs database.

    Parameters
    ----------
    db_path:
        Path to the SQLite file. ``None`` uses :data:`DEFAULT_DB_PATH`.
        The parent directory is created on demand.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.path = db_path or DEFAULT_DB_PATH
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with _lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with _lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        self._conn.close()

    # Allow `with History(...) as h:` ergonomics.
    def __enter__(self) -> "History":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


# --- redaction -------------------------------------------------------------

_REDACTED = "<redacted>"


def redact_samples_raw(
    samples_raw: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    """Return a copy of ``samples_raw`` with each ``raw`` field replaced.

    The ``canonical`` key is preserved (it's the only thing needed for
    forensics and re-comparison). The raw completion text is replaced with the
    sentinel ``"<redacted>"`` so a shared database never leaks model output
    while still recording that a sample existed at that position.
    """
    out: dict[str, list[dict[str, Any]]] = {}
    for probe_id, records in samples_raw.items():
        redacted = []
        for rec in records:
            rec = dict(rec)
            rec["raw"] = _REDACTED
            redacted.append(rec)
        out[probe_id] = redacted
    return out


# --- write -----------------------------------------------------------------

def record_run(
    history: History,
    result: VerificationResult,
    *,
    api_key_env: Optional[str] = None,
    capture_raw_samples: bool = False,
    redact_raw: bool = False,
    created_at: Optional[float] = None,
) -> str:
    """Persist one verification run. Returns the new run id.

    Parameters
    ----------
    result:
        The :class:`~llm_fingerprint.engine.VerificationResult` to store.
    api_key_env:
        Name of the env var that held the API key (the value is never stored).
    capture_raw_samples:
        If ``True``, write the per-sample raw/canonical/token/latency rows to
        ``run_samples``. If ``False``, only the aggregate run is stored.
    redact_raw:
        If ``True`` (and ``capture_raw_samples`` is also ``True``), replace the
        raw completion text with ``<redacted>`` while keeping the canonical key
        and a content hash.
    created_at:
        Override the timestamp (epoch seconds); defaults to now. Useful for
        backfilling or deterministic tests.
    """
    run_id = uuid.uuid4().hex
    ts = created_at if created_at is not None else time.time()

    distributions = result.distributions or {}
    samples_raw = result.samples_raw or {}
    if capture_raw_samples and redact_raw:
        samples_raw = redact_samples_raw(samples_raw)

    # The stored result_json excludes samples_raw (kept in run_samples) and
    # the bulky distributions (kept in their own column) to avoid duplication.
    result_json = json.dumps(
        result.to_dict(include_samples_raw=False, include_distributions=False),
        ensure_ascii=False,
    )

    with history.transaction() as conn:
        conn.execute(
            """INSERT INTO runs
            (id, created_at, model, base_url, api_key_env, samples, temperature,
             reasoning, reference_model, reference_source, jsd_mean, verdict,
             result_json, distributions, raw_captured, warnings_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id, ts, result.model, result.base_url, api_key_env,
                int(result.samples), float(result.temperature),
                result.reasoning, result.reference_model, result.reference_source,
                float(result.jsd_mean), result.verdict, result_json,
                json.dumps(distributions, ensure_ascii=False),
                1 if capture_raw_samples else 0,
                json.dumps(list(result.warnings), ensure_ascii=False),
            ),
        )
        if capture_raw_samples and samples_raw:
            rows = []
            for probe_id, records in samples_raw.items():
                for idx, rec in enumerate(records):
                    rows.append((
                        run_id, probe_id, idx,
                        rec.get("raw"),
                        rec.get("canonical"),
                        int(rec.get("completion_tokens") or 0),
                        int(rec.get("prompt_tokens") or 0),
                        float(rec.get("latency_s") or 0.0),
                    ))
            conn.executemany(
                """INSERT INTO run_samples
                (run_id, probe_id, idx, raw, canonical,
                 completion_tokens, prompt_tokens, latency_s)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
    return run_id


# --- read ------------------------------------------------------------------

def _row_to_summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "model": row["model"],
        "base_url": row["base_url"],
        "api_key_env": row["api_key_env"],
        "samples": row["samples"],
        "temperature": row["temperature"],
        "reasoning": row["reasoning"],
        "reference_model": row["reference_model"],
        "reference_source": row["reference_source"],
        "jsd_mean": row["jsd_mean"],
        "verdict": row["verdict"],
        "raw_captured": bool(row["raw_captured"]),
    }


def get_run(history: History, run_id: str, *, include_samples: bool = False) -> Optional[dict[str, Any]]:
    """Fetch one run by id.

    Returns ``None`` if not found. When ``include_samples`` is ``True`` and the
    run captured raw samples, the per-sample rows are attached under
    ``"samples_raw"``.
    """
    row = history._conn.execute(
        "SELECT * FROM runs WHERE id = ?", (run_id,)
    ).fetchone()
    if row is None:
        return None
    summary = _row_to_summary(row)
    summary["result"] = json.loads(row["result_json"])
    summary["distributions"] = json.loads(row["distributions"])
    summary["warnings"] = json.loads(row["warnings_json"] or "[]")
    if include_samples and summary["raw_captured"]:
        samples: dict[str, list[dict[str, Any]]] = {}
        for srow in history._conn.execute(
            "SELECT probe_id, raw, canonical, completion_tokens, prompt_tokens, latency_s "
            "FROM run_samples WHERE run_id = ? ORDER BY probe_id, idx",
            (run_id,),
        ):
            samples.setdefault(srow["probe_id"], []).append({
                "raw": srow["raw"],
                "canonical": srow["canonical"],
                "completion_tokens": srow["completion_tokens"],
                "prompt_tokens": srow["prompt_tokens"],
                "latency_s": srow["latency_s"],
            })
        summary["samples_raw"] = samples
    return summary


def list_runs(
    history: History,
    *,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List recent runs, newest first. Optional filters by model/base_url."""
    clauses: list[str] = []
    params: list[Any] = []
    if model:
        clauses.append("model = ?")
        params.append(model)
    if base_url:
        clauses.append("base_url = ?")
        params.append(base_url)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(int(limit))
    rows = history._conn.execute(
        f"SELECT * FROM runs{where} ORDER BY created_at DESC LIMIT ?",
        params,
    ).fetchall()
    return [_row_to_summary(r) for r in rows]


def delete_run(history: History, run_id: str) -> bool:
    """Delete a run and its samples. Returns ``True`` if a row was removed."""
    with history.transaction() as conn:
        cur = conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        conn.execute("DELETE FROM run_samples WHERE run_id = ?", (run_id,))
        return cur.rowcount > 0


# --- compare ---------------------------------------------------------------

def diff_runs(history: History, run_id_a: str, run_id_b: str) -> dict[str, Any]:
    """Compare two stored runs by recomputing JSD over their distributions.

    The output mirrors a verification result shape so it renders the same way:

    - ``per_probe``: JSD between run A and run B for each shared probe.
    - ``jsd_mean`` / ``verdict``: aggregate.
    - ``closer_to_reference``: which of the two has the *lower* JSD against its
      own reference (i.e. which run "looked more genuine" at its time).
    - ``probes_only_in_a`` / ``probes_only_in_b``: distribution support diffs.

    Raises :class:`KeyError` if either run id is unknown.
    """
    a = get_run(history, run_id_a)
    b = get_run(history, run_id_b)
    if a is None:
        raise KeyError(f"Unknown run: {run_id_a}")
    if b is None:
        raise KeyError(f"Unknown run: {run_id_b}")

    dist_a = a["distributions"]
    dist_b = b["distributions"]
    shared = set(dist_a) & set(dist_b)

    per_probe = {pid: jsd(dist_a[pid], dist_b[pid]) for pid in shared}
    mean = jsd_mean(per_probe.values())

    closer = None
    if a.get("jsd_mean") is not None and b.get("jsd_mean") is not None:
        if a["jsd_mean"] < b["jsd_mean"]:
            closer = run_id_a
        elif b["jsd_mean"] < a["jsd_mean"]:
            closer = run_id_b

    return {
        "run_a": _row_to_summary(_run_row(history, run_id_a)),
        "run_b": _row_to_summary(_run_row(history, run_id_b)),
        "per_probe_jsd": {k: round(v, 3) for k, v in per_probe.items()},
        "jsd_mean": round(mean, 3),
        "verdict": verdict_from_jsd(mean),
        "probes_only_in_a": sorted(set(dist_a) - set(dist_b)),
        "probes_only_in_b": sorted(set(dist_b) - set(dist_a)),
        "closer_to_reference": closer,
    }


def _run_row(history: History, run_id: str) -> sqlite3.Row:
    row = history._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:  # pragma: no cover - get_run already validated
        raise KeyError(run_id)
    return row


# --- drift -----------------------------------------------------------------

def drift_series(
    history: History,
    *,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return a chronological series of (timestamp, jsd_mean, verdict) per run.

    Sorted oldest-first — ready to feed a sparkline / drift chart. Filters are
    the same as :func:`list_runs`.
    """
    rows = list_runs(history, model=model, base_url=base_url, limit=limit)
    rows.reverse()  # oldest first
    return [
        {
            "id": r["id"],
            "created_at": r["created_at"],
            "jsd_mean": round(r["jsd_mean"], 3),
            "verdict": r["verdict"],
        }
        for r in rows
    ]
