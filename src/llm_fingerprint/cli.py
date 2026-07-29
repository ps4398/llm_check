"""Command-line interface: ``verify``, ``collect``, ``audit``.

Mirrors the product spec (section 5) commands exactly. JSON is written to
stdout for machine consumption; human-facing progress and warnings go to
stderr so stdout remains parseable.

The CLI is a thin layer over :mod:`.engine`, :mod:`.references`, and
:mod:`.report_*`. It does not implement the fingerprint math itself.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional

from . import __version__
from .api import ApiClient, ApiError, resolve_api_key
from .config import AuditConfig, load_config
from .engine import Fingerprint, run_verification, collect, compare
from .history import (
    DEFAULT_DB_PATH as DEFAULT_HISTORY_DB,
    History,
    diff_runs,
    drift_series,
    get_run,
    list_runs,
    record_run,
)
from .probes import ALL_PROBE_IDS, select_probes
from .references import load_reference, load_reference_by_model, save_reference
from .report_html import render_audit_html, save_html
from .report_json import render_audit_summary, render_json

__all__ = ["main", "build_parser"]


def _client(
    base_url: str,
    api_key_env: str,
    *,
    explicit_key: Optional[str] = None,
    rate_limit_rpm: Optional[int] = None,
) -> ApiClient:
    key = resolve_api_key(api_key_env or None, explicit=explicit_key)
    return ApiClient(base_url, key, rate_limit_rpm=rate_limit_rpm)


def _parse_extra_body(raw: Optional[str]) -> Optional[dict]:
    """Parse the ``--extra-body`` JSON string into a dict, or None.

    Used to inject provider-specific request fields (e.g. Venice's
    ``venice_parameters``) without touching the core. Invalid JSON raises a
    ``ValueError`` that the caller surfaces as a usage error.
    """
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--extra-body is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("--extra-body must be a JSON object (dict).")
    return parsed


def _progress(probe_id: str, done: int, total: int) -> None:
    print(f"  [{probe_id}] {done}/{total}", file=sys.stderr)


def _err(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)


def _record_history(
    args: argparse.Namespace,
    result,
    *,
    api_key_env: str = "",
) -> None:
    """Persist a verification result to the history DB (unless --no-history).

    Reads ``--db``, ``--no-history``, ``--save-raw`` and ``--redact-raw`` from
    ``args``. Safe to call when those attributes are absent (collect/audit
    paths that don't set them).
    """
    if getattr(args, "no_history", False):
        return
    db_path = getattr(args, "db", None) or DEFAULT_HISTORY_DB
    save_raw = getattr(args, "save_raw", False)
    redact_raw = getattr(args, "redact_raw", False)
    try:
        history = History(db_path)
        try:
            run_id = record_run(
                history, result,
                api_key_env=api_key_env or None,
                capture_raw_samples=save_raw,
                redact_raw=redact_raw,
            )
        finally:
            history.close()
        print(f"recorded run {run_id} -> {db_path}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 — history must never break a run.
        print(f"WARNING: could not record history: {exc}", file=sys.stderr)


# --- argparse construction -------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm-fingerprint",
        description="Black-box verification of LLM providers via response fingerprints.",
    )
    parser.add_argument("--version", action="version", version=f"llm-fingerprint {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # verify ---------------------------------------------------------------
    pv = sub.add_parser("verify", help="Verify a provider's model against a reference.")
    pv.add_argument("--base-url", required=True)
    pv.add_argument("--api-key-env", default="")
    pv.add_argument("--model", required=True)
    # Reference: file, or live cross-reference against another endpoint.
    pv.add_argument("--reference", help="Path to a reference fingerprint JSON file.")
    pv.add_argument("--ref-base-url", help="Live cross-reference: collect from this endpoint.")
    pv.add_argument("--ref-model", help="Live cross-reference: model id at the reference endpoint.")
    pv.add_argument("--ref-api-key-env", default="")
    pv.add_argument("--ref-dir", default="refs", help="Directory for auto reference lookup.")
    pv.add_argument("--samples", type=int, default=25)
    pv.add_argument("--max-tokens", type=int, default=16)
    pv.add_argument("--temperature", type=float, default=1.0)
    pv.add_argument("--reasoning", choices=["on", "off"], default="off")
    pv.add_argument("--probes", nargs="+", choices=list(ALL_PROBE_IDS),
                    help="Subset of probes to use (default: all in the reference).")
    pv.add_argument("--report", help="Optional HTML report output path.")
    pv.add_argument("--config", help="YAML config (overrides individual flags where set).")
    pv.add_argument(
        "--extra-body", default=None,
        help="JSON object merged into each request body (provider-specific fields, "
             "e.g. '{\"venice_parameters\":{\"include_venice_system_prompt\":false}}').",
    )
    pv.add_argument(
        "--rate-limit-rpm", type=int, default=None,
        help="Cap outgoing requests at this many per minute (proactive throttle). "
             "Set below the provider's RPM ceiling, e.g. 55 for Venice L-tier (60 RPM).",
    )
    # History flags (shared shape with `audit`).
    pv.add_argument("--db", default=None, help="History DB path (default: $LFV_DB_PATH or ~/.llm-fingerprint/history.db).")
    pv.add_argument("--no-history", action="store_true", help="Do not record this run to the history DB.")
    pv.add_argument("--save-raw", action="store_true", help="Store per-sample raw answers in the history DB.")
    pv.add_argument("--redact-raw", action="store_true", help="With --save-raw, replace raw text with <redacted>.")

    # collect --------------------------------------------------------------
    pc = sub.add_parser("collect", help="Collect a reference fingerprint from an official endpoint.")
    pc.add_argument("--base-url", required=True)
    pc.add_argument("--api-key-env", default="")
    pc.add_argument("--model", required=True)
    pc.add_argument("--out", default=None, help="Output JSON path for the reference.")
    pc.add_argument("--samples", type=int, default=25)
    pc.add_argument("--max-tokens", type=int, default=16)
    pc.add_argument("--temperature", type=float, default=1.0)
    pc.add_argument("--reasoning", choices=["on", "off"], default="off")
    pc.add_argument("--probes", nargs="+", choices=list(ALL_PROBE_IDS))
    pc.add_argument(
        "--extra-body", default=None,
        help="JSON object merged into each request body (provider-specific fields, "
             "e.g. '{\"venice_parameters\":{\"include_venice_system_prompt\":false}}').",
    )
    pc.add_argument(
        "--rate-limit-rpm", type=int, default=None,
        help="Cap outgoing requests at this many per minute (proactive throttle). "
             "Set below the provider's RPM ceiling, e.g. 55 for Venice L-tier (60 RPM).",
    )
    pc.add_argument(
        "--dry-run", action="store_true",
        help="Estimate the dollar + token cost of this run without making any API "
             "calls, then exit. Pairs with --price-in/--price-out or --models-file.",
    )
    pc.add_argument(
        "--models-file", default=None,
        help="Path to a saved GET /models response (JSON) used to auto-resolve "
             "pricing for --dry-run. E.g. refs/venice/_models_raw.json.",
    )
    pc.add_argument(
        "--price-in", type=float, default=None,
        help="Override USD price per 1M input tokens (for --dry-run).",
    )
    pc.add_argument(
        "--price-out", type=float, default=None,
        help="Override USD price per 1M output tokens (for --dry-run).",
    )
    pc.add_argument(
        "--num-models", type=int, default=1,
        help="Scale the estimate across this many models with the same shape "
             "(for --dry-run planning of a multi-model collect batch).",
    )

    # audit ----------------------------------------------------------------
    pa = sub.add_parser("audit", help="Batch-audit all models of a provider.")
    pa.add_argument("--base-url", required=True)
    pa.add_argument("--api-key-env", default="")
    pa.add_argument("--models-file", help="One model id per line.")
    pa.add_argument("--reference-dir", default="refs")
    pa.add_argument("--report", help="HTML/JSON report output path (.html or .json).")
    pa.add_argument("--samples", type=int, default=25)
    pa.add_argument("--max-tokens", type=int, default=16)
    pa.add_argument("--temperature", type=float, default=1.0)
    pa.add_argument("--reasoning", choices=["on", "off"], default="off")
    pa.add_argument("--config", help="YAML config (preferred over individual flags).")
    pa.add_argument(
        "--extra-body", default=None,
        help="JSON object merged into each request body (provider-specific fields, "
             "e.g. '{\"venice_parameters\":{\"include_venice_system_prompt\":false}}').",
    )
    pa.add_argument(
        "--rate-limit-rpm", type=int, default=None,
        help="Cap outgoing requests at this many per minute (proactive throttle). "
             "Set below the provider's RPM ceiling, e.g. 55 for Venice L-tier (60 RPM).",
    )
    # History flags (shared shape with `verify`).
    pa.add_argument("--db", default=None, help="History DB path (default: $LFV_DB_PATH or ~/.llm-fingerprint/history.db).")
    pa.add_argument("--no-history", action="store_true", help="Do not record these runs to the history DB.")
    pa.add_argument("--save-raw", action="store_true", help="Store per-sample raw answers in the history DB.")
    pa.add_argument("--redact-raw", action="store_true", help="With --save-raw, replace raw text with <redacted>.")

    # history --------------------------------------------------------------
    ph = sub.add_parser("history", help="Browse and compare past verification runs.")
    phs = ph.add_subparsers(dest="history_command", required=True)

    ph_list = phs.add_parser("list", help="List recent runs.")
    ph_list.add_argument("--model", default=None)
    ph_list.add_argument("--base-url", default=None)
    ph_list.add_argument("--limit", type=int, default=25)
    ph_list.add_argument("--db", default=None, help="History DB path.")

    ph_show = phs.add_parser("show", help="Show one run in full (JSON).")
    ph_show.add_argument("run_id")
    ph_show.add_argument("--samples", action="store_true", help="Include captured per-sample rows.")
    ph_show.add_argument("--db", default=None, help="History DB path.")

    ph_diff = phs.add_parser("diff", help="Recompute JSD between two stored runs.")
    ph_diff.add_argument("run_id_a")
    ph_diff.add_argument("run_id_b")
    ph_diff.add_argument("--db", default=None, help="History DB path.")

    ph_drift = phs.add_parser("drift", help="Show the JSD time-series for a model/endpoint.")
    ph_drift.add_argument("--model", default=None)
    ph_drift.add_argument("--base-url", default=None)
    ph_drift.add_argument("--limit", type=int, default=100)
    ph_drift.add_argument("--db", default=None, help="History DB path.")

    return parser


# --- commands --------------------------------------------------------------

def cmd_verify(args: argparse.Namespace) -> int:
    client = _client(args.base_url, args.api_key_env, rate_limit_rpm=getattr(args, "rate_limit_rpm", None))

    # Provider-specific request-body fields (e.g. Venice system-prompt toggle).
    try:
        extra_body = _parse_extra_body(getattr(args, "extra_body", None))
    except ValueError as exc:
        _err(str(exc))
        return 2

    # 1. Resolve the reference fingerprint.
    reference: Optional[Fingerprint] = None
    reference_source = ""

    if args.ref_base_url:
        if not args.ref_model:
            _err("--ref-base-url requires --ref-model.")
            return 2
        print(f"Collecting live reference from {args.ref_base_url} ...", file=sys.stderr)
        ref_client = _client(
            args.ref_base_url, args.ref_api_key_env,
            rate_limit_rpm=getattr(args, "rate_limit_rpm", None),
        )
        reference, _ = collect(
            ref_client, args.ref_model, samples=args.samples,
            temperature=args.temperature, max_tokens=args.max_tokens,
            reasoning=args.reasoning, extra_body=extra_body, progress=_progress,
        )
        reference_source = f"live:{args.ref_base_url}::{args.ref_model}"
    elif args.reference:
        reference = load_reference(args.reference)
        reference_source = f"file:{args.reference}"
    else:
        reference = load_reference_by_model(args.model, args.ref_dir)
        if reference is None:
            _err(
                f"No reference found for model {args.model!r} in {args.ref_dir!r}. "
                f"Run `llm-fingerprint collect` first, or pass --reference / --ref-base-url."
            )
            return 2
        reference_source = f"auto:{args.ref_dir}"

    # 2. Optionally restrict the reference to a subset of probes.
    if args.probes:
        reference.distributions = {
            pid: dist for pid, dist in reference.distributions.items() if pid in set(args.probes)
        }

    # 3. Run verification.
    print(f"Verifying {args.model} at {args.base_url} ...", file=sys.stderr)
    result = run_verification(
        client, args.model, reference,
        samples=args.samples, temperature=args.temperature,
        max_tokens=args.max_tokens, reasoning=args.reasoning,
        reference_source=reference_source, capture_raw=args.save_raw,
        extra_body=extra_body, progress=_progress,
    )

    # 4. Emit JSON to stdout (compact contract).
    print(render_json(result))

    # 5. Record to history DB (best-effort; never breaks the run).
    _record_history(args, result, api_key_env=args.api_key_env)

    if args.report:
        path = save_html(result, args.report, reference=reference)
        print(f"Wrote HTML report -> {path}", file=sys.stderr)
    return 0 if result.verdict != "MISMATCH" else 0  # verdict is not an error code


def cmd_collect(args: argparse.Namespace) -> int:
    # --dry-run: estimate cost without making any API calls.
    if getattr(args, "dry_run", False):
        return _run_collect_dry_run(args)

    if not args.out:
        _err("--out is required (unless --dry-run is set).")
        return 2

    client = _client(args.base_url, args.api_key_env, rate_limit_rpm=getattr(args, "rate_limit_rpm", None))
    probes = select_probes(args.probes) if args.probes else None
    try:
        extra_body = _parse_extra_body(getattr(args, "extra_body", None))
    except ValueError as exc:
        _err(str(exc))
        return 2
    print(f"Collecting reference for {args.model} from {args.base_url} ...", file=sys.stderr)
    fingerprint, _ = collect(
        client, args.model, probes=probes, samples=args.samples,
        temperature=args.temperature, max_tokens=args.max_tokens,
        reasoning=args.reasoning, extra_body=extra_body, progress=_progress,
    )
    out = save_reference(fingerprint, args.out)
    print(f"Wrote reference -> {out}", file=sys.stderr)
    # Also print the path as JSON on stdout for scripting.
    print(json.dumps({"reference_path": str(out), "model": fingerprint.model}))
    return 0


def _run_collect_dry_run(args: argparse.Namespace) -> int:
    """Estimate the dollar + token cost of the configured collect run.

    No network calls are made. Pricing is resolved from explicit overrides, a
    saved /models file, or falls back to unknown. The estimate is an upper
    bound (output tokens bounded by --max-tokens) and is scaled across
    --num-models for multi-model batch planning.
    """
    from .pricing import (
        DEFAULT_NUM_PROBES,
        estimate_cost,
        resolve_pricing,
    )

    num_probes = len(args.probes) if args.probes else DEFAULT_NUM_PROBES
    pricing = resolve_pricing(
        args.model,
        models_file=args.models_file,
        price_in=args.price_in,
        price_out=args.price_out,
    )
    est = estimate_cost(
        model=args.model,
        samples=args.samples,
        pricing=pricing,
        num_probes=num_probes,
        max_tokens=args.max_tokens,
        reasoning=args.reasoning,
    )

    num_models = max(1, getattr(args, "num_models", 1) or 1)
    # Human-readable report to stderr; machine JSON to stdout.
    _print_cost_report(est, num_models=num_models, phase="collect")
    summary = {
        "dry_run": True,
        "per_model": est.as_dict(),
        "num_models": num_models,
        "totals": {
            "requests": est.requests * num_models,
            "est_input_tokens": est.est_input_tokens * num_models,
            "est_output_tokens": est.est_output_tokens * num_models,
            "est_total_tokens": est.est_total_tokens * num_models,
            "cost_usd": (est.cost_usd * num_models) if est.cost_usd is not None else None,
        },
        # A verify run has the same shape as collect, so the per-model estimate
        # doubles as the verify estimate; total for collect+verify is 2x.
        "note": (
            "estimate is an upper bound (output bounded by max_tokens). "
            "A verify run has the same shape; collect+verify total = 2x per-model cost."
        ),
    }
    print(json.dumps(summary, indent=2))
    return 0


def _print_cost_report(est, *, num_models: int, phase: str) -> None:
    """Pretty-print a cost estimate to stderr for the operator."""
    cost_str = f"${est.cost_usd:.4f}" if est.cost_usd is not None else "UNKNOWN"
    print(f"Dry-run cost estimate ({phase}) — no API calls made:", file=sys.stderr)
    print(file=sys.stderr)
    print(f"  model            : {est.model}", file=sys.stderr)
    print(
        f"  pricing          : "
        f"${est.pricing.input_per_mtok:g} in / ${est.pricing.output_per_mtok:g} out per 1M tok "
        f"({est.pricing.source})",
        file=sys.stderr,
    )
    print(
        f"  run shape        : {est.samples} samples x {est.num_probes} probes "
        f"= {est.requests} requests",
        file=sys.stderr,
    )
    print(
        f"  est tokens/req   : ~{est.est_input_tokens // max(1, est.requests)} in + "
        f"~{est.est_output_tokens // max(1, est.requests)} out",
        file=sys.stderr,
    )
    print(
        f"  est tokens (1mdl): "
        f"{est.est_input_tokens:,} in + {est.est_output_tokens:,} out "
        f"= {est.est_total_tokens:,} total",
        file=sys.stderr,
    )
    print(f"  est cost (1 mdl) : {cost_str}", file=sys.stderr)
    if num_models > 1:
        total = est.cost_usd * num_models if est.cost_usd is not None else None
        total_str = f"${total:.4f}" if total is not None else "UNKNOWN"
        print(
            f"  est cost ({num_models} mdl): {total_str}  "
            f"(collect only; collect+verify = 2x)",
            file=sys.stderr,
        )
    for note in est.notes:
        print(f"  note             : {note}", file=sys.stderr)
    print(file=sys.stderr)


def cmd_audit(args: argparse.Namespace) -> int:
    # 1. Load config or build models list.
    if args.config:
        cfg: AuditConfig = load_config(args.config)
        base_url = args.base_url
        api_key_env = args.api_key_env
        models = []
        for target in cfg.targets:
            models.append(target.model)
        if not models and args.models_file:
            models = _read_models_file(args.models_file)
    else:
        if not args.models_file:
            _err("audit requires --models-file or --config.")
            return 2
        models = _read_models_file(args.models_file)
        cfg = AuditConfig(samples=args.samples, references_dir=args.reference_dir)
        base_url = args.base_url
        api_key_env = args.api_key_env

    if not models:
        _err("No models to audit.")
        return 2

    try:
        extra_body = _parse_extra_body(getattr(args, "extra_body", None))
    except ValueError as exc:
        _err(str(exc))
        return 2

    client = _client(base_url, api_key_env, rate_limit_rpm=getattr(args, "rate_limit_rpm", None))
    results = []
    for model in models:
        reference = load_reference_by_model(model, cfg.references_dir)
        if reference is None:
            print(f"  [skip] {model}: no reference in {cfg.references_dir}", file=sys.stderr)
            continue
        print(f"  Auditing {model} ...", file=sys.stderr)
        try:
            result = run_verification(
                client, model, reference,
                samples=cfg.samples or args.samples,
                temperature=args.temperature,
                max_tokens=args.max_tokens,
                reasoning=args.reasoning,
                reference_source=f"auto:{cfg.references_dir}",
                capture_raw=args.save_raw,
                extra_body=extra_body,
                progress=_progress,
            )
        except ApiError as exc:
            _err(f"{model}: {exc}")
            continue
        results.append(result)
        _record_history(args, result, api_key_env=api_key_env)

    summary = render_audit_summary(results)
    print(json.dumps(summary, indent=2))
    if args.report:
        report_path = Path(args.report)
        if report_path.suffix.lower() == ".html":
            html = render_audit_html(summary, results)
            report_path.write_text(html, encoding="utf-8")
        else:
            report_path.write_text(
                json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        print(f"Wrote report -> {report_path}", file=sys.stderr)
    return 0


def _read_models_file(path: str) -> list[str]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def cmd_history(args: argparse.Namespace) -> int:
    """Browse / compare past runs from the history DB."""
    history = History(args.db or DEFAULT_HISTORY_DB)
    try:
        if args.history_command == "list":
            rows = list_runs(
                history, model=args.model, base_url=args.base_url, limit=args.limit,
            )
            # Human-readable table on stdout (still greppable); JSON if empty.
            if not rows:
                print(json.dumps({"runs": []}))
                return 0
            print(f"{'created':<20} {'verdict':<10} {'jsd':>6}  {'model':<24} {'id'}")
            print("-" * 80)
            for r in rows:
                when = _format_ts(r["created_at"])
                print(f"{when:<20} {r['verdict']:<10} {r['jsd_mean']:>6.3f}  "
                      f"{r['model'][:24]:<24} {r['id']}")
            return 0

        if args.history_command == "show":
            run = get_run(history, args.run_id, include_samples=args.samples)
            if run is None:
                _err(f"No run with id {args.run_id!r}.")
                return 2
            print(json.dumps(run, indent=2, ensure_ascii=False, default=_json_default))
            return 0

        if args.history_command == "diff":
            out = diff_runs(history, args.run_id_a, args.run_id_b)
            print(json.dumps(out, indent=2, ensure_ascii=False, default=_json_default))
            return 0

        if args.history_command == "drift":
            series = drift_series(
                history, model=args.model, base_url=args.base_url, limit=args.limit,
            )
            print(json.dumps({"series": series}, indent=2, ensure_ascii=False, default=_json_default))
            return 0
    finally:
        history.close()
    return 2


def _format_ts(epoch: float) -> str:
    """Format an epoch timestamp as a compact local string for the list view."""
    import datetime as _dt
    return _dt.datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")


def _json_default(obj):
    """Fallback JSON serializer for sqlite3.Row / pathlib objects."""
    if hasattr(obj, "keys") and hasattr(obj, "__getitem__"):
        return dict(obj)
    return str(obj)


# --- entry point -----------------------------------------------------------

def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            return cmd_verify(args)
        if args.command == "collect":
            return cmd_collect(args)
        if args.command == "audit":
            return cmd_audit(args)
        if args.command == "history":
            return cmd_history(args)
    except ApiError as exc:
        _err(str(exc))
        return 3
    except KeyError as exc:
        _err(str(exc).strip("'"))
        return 2
    except KeyboardInterrupt:
        _err("Interrupted.")
        return 130
    parser.error(f"Unknown command: {args.command}")
    return 2
