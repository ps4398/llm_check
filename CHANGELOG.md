# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Switched the code and documentation from MIT to [MIT + NO CLAUDE (MITNC-1.0)](./LICENSE).
  The Zenodo dataset remains under CC-BY-4.0.

### Added — provider compatibility, cost estimation & rate-limit safety

- **`--extra-body` flag** (`verify`/`collect`/`audit`): merges a JSON object
  into every request body, so provider-specific fields can be passed without
  touching the core. Typical use: an opt-out of an injected system-prompt
  wrapper (drops `prompt_tokens` from ~1800 to ~23).
- **Universal reasoning-suppression fallback** (`api.py`): strict validators
  reject the multi-vendor `thinking`/`reasoning=False` suppression fields with
  HTTP 400, which previously aborted the whole run. The client now attempts a
  shrinking sequence of suppression sets
  (`reasoning_effort`+`thinking`+`reasoning` → `reasoning_effort` → none) and
  caches the first one the endpoint accepts, so subsequent probes skip the
  fallback dance. Heuristic detection (`_blames_suppression`) only fires on a
  400 that names a suppression key actually sent, so unrelated 400s still
  surface.
- **Rate-limit handling** (`api.py`): two-layer protection against 429s.
  - *Reactive*: on 429 the client honors `Retry-After` and the provider's
    `x-ratelimit-reset-requests` (Unix timestamp), capped at 60s with jitter,
    instead of the fixed exponential backoff.
  - *Proactive*: `--rate-limit-rpm N` (`verify`/`collect`/`audit`) enforces a
    `60/N`-second minimum spacing between successive requests so the run stays
    under the provider's RPM ceiling by construction.
- **Cost estimation** (`pricing.py`, zero-dep): `collect --dry-run` predicts the
  dollar + token cost of a run *without making any API calls*. Pricing is
  resolved from explicit `--price-in`/`--price-out`, a saved `GET /models`
  response (`--models-file`), or reported as unknown. Output tokens are bounded
  by `--max-tokens` so the estimate is a conservative upper bound; `--num-models
  N` scales it for multi-model batch planning. JSON on stdout, human report on
  stderr.
- **`--out` now optional in `collect`** (required only without `--dry-run`).

### Documentation — provider field studies

- During development the method was validated end-to-end against a number of
  shadow providers (resellers/aggregators) using a trusted reference set. Those
  per-provider field studies and their collected run artifacts are not part of
  the public release; the methodology itself is documented in
  [`PROVIDER_TESTING_GUIDE.md`](./PROVIDER_TESTING_GUIDE.md) and a worked
  example lives in [`examples/verify_provider.sh`](./examples/verify_provider.sh).

### Tests
- 31 new tests across `test_api.py`, `test_cli.py`, `test_pricing.py`, and the
  new `mock_server_strict` / `mock_server_rate_limited` fixtures: extra-body
  merge, suppression fallback + caching, rate-limit spacing + 429 header
  parsing, **socket read-timeout retry** regression, pricing parser, cost-calc
  upper-bound, and `collect --dry-run` end-to-end. Total now **201**.

### Fixed
- **`api.py`**: a socket read timeout (`TimeoutError`, which in Python 3.10+
  `socket.timeout` is an alias for) raised by `resp.read()` was not caught by
  the `URLError` handler and aborted the whole run. It is now caught alongside
  `OSError` and retried with backoff.

## [Unreleased (prior)]

### Added — run history & cross-run comparison
- **`src/llm_fingerprint/history.py`**: unified SQLite persistence for
  verification runs. Tables `runs` (verdict, JSD, forensics, live
  distributions) and `run_samples` (opt-in per-sample
  raw/canonical/token/latency). API: `record_run`, `get_run`, `list_runs`,
  `diff_runs` (honest JSD recompute over stored distributions, with
  `closer_to_reference`), `drift_series`, `delete_run`.
- **Privacy**: API keys are never stored (only the env-var name). Raw answer
  text is opt-in (`capture_raw_samples`) and can be redacted on the fly
  (`redact_raw` → `<redacted>`, canonical key preserved).
- **CLI**: new `history` command (`list`/`show`/`diff`/`drift`); `verify` and
  `audit` now record runs by default; new flags `--db`, `--no-history`,
  `--save-raw`, `--redact-raw`. The stdout JSON contract is unchanged
  (compact, no raw/distributions).
- **Engine**: `VerificationResult` carries `temperature`, `reasoning`,
  `distributions`, and (opt-in) `samples_raw`; `run_verification` gained
  `capture_raw`. `to_dict`/`from_dict` round-trip the new fields.

### Added — agent documentation
- `AGENTS.md`: repository orientation and conventions for AI coding agents.
- `SKILL.md`: auto-trigger skill with a decision tree, copy-paste patterns,
  result interpretation, and safety/privacy guidance.
- `docs/cli-reference.md`: machine-readable CLI contract (commands, flags,
  JSON shape, history schema, probe ids, verdict thresholds).

### Tests
- 29 new tests (`test_history.py`, `TestCaptureRaw`, `TestHistoryFlow`):
  record/get round-trip, raw capture + redaction, list filtering, diff
  (identical/disjoint/probe-support/closer-to-reference), drift ordering,
  delete, and end-to-end CLI history flow against the mock server. Total now
  **169**; `history.py` coverage 95%, `engine.py` 92%.

## [1.0.0] — 2026-07-27

Initial standalone release of LLM Fingerprint Verify, implementing the
core MVP → v1.2 roadmap.

### Added — MVP (v1.0)
- **JSD core** (`jsd.py`): Jensen–Shannon Divergence over discrete response
  distributions, symmetric and bounded to `[0,1]`; split-half self-JSD for
  backend-pool detection; verdict thresholds (≤0.25 MATCH, 0.25–0.35
  UNCERTAIN, >0.35 MISMATCH).
- **8-probe battery** (`probes.py`): `num100`, `num1000`, `color`, `coin`,
  `letter`, `weekday`, `month`, `dice`, each tagged with discriminative
  strength; behavioral probes (identity, cutoff, system-prompt, alignment).
- **Normalization** (`normalize.py`): per-probe canonicalization of free-form
  completions into stable distribution keys.
- **Forensics module** (`forensics.py`): response-caching detection (dominance
  ratio), hidden-system-prompt padding detection, latency and token usage
  aggregation, split-half pool detection.
- **Zero-dep API client** (`api.py`): `urllib`-based OpenAI-compatible client
  with retry/backoff, reasoning suppression, latency timing, usage capture.
- **Engine** (`engine.py`): end-to-end `collect → compare → forensics →
  verdict` orchestration.
- **CLI** (`cli.py`): `verify`, `collect`, `audit` commands; JSON on stdout,
  progress/warnings on stderr.
- **References** (`references.py`): JSON storage, auto-lookup by model name,
  live cross-reference, Zenodo dataset conversion.

### Added — UX (v1.1)
- **HTML reports** (`report_html.py`): standalone, self-contained HTML with
  inline SVG distribution charts; batch-audit summary page.
- **YAML config** (`config.py`): declarative repeatable audits with a built-in
  minimal parser (zero-dep) and opt-in PyYAML via `[yaml]` extra.

### Added — Extended probes (v1.2)
- **Alignment profiling** (`advanced.py`): LLMmap-style crafted queries with a
  rule-based family classifier.
- **Glitch tokens**: curated GPT-family tokenizer-artifact probes.
- **Logprobs analysis**: top-token probability fingerprinting where the
  endpoint supports it.

### Added — Tooling
- Test suite covering JSD math, normalization (all probe kinds), forensics,
  references, config parsing, report rendering, and end-to-end pipeline via an
  in-process mock OpenAI-compatible server.

### Documentation
- `README.md` with install, quick start, limitations, and architecture.
- `LICENSE` (MIT).

[Unreleased]: https://github.com/ps4398/llm_check/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/ps4398/llm_check/releases/tag/v1.0.0
