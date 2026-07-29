# CLI Reference (machine-readable)

Programmatic reference for the `llm-fingerprint` CLI. Generated to match
`src/llm_fingerprint/cli.py::build_parser`. AI agents can parse this without
reading prose.

- Entry point: `llm-fingerprint` (also: `python -m llm_fingerprint`)
- Exit codes: `0` success (incl. MISMATCH — a verdict is a result, not an
  error); `2` usage / "not found" error; `3` API/transport error; `130`
  interrupted.
- **stdout**: compact JSON for `verify`/`audit`/`history show|diff|drift`;
  human table for `history list`; JSON for `collect`. **stderr**: progress +
  warnings. Never parse stderr for data.

---

## Global

| Flag | Effect |
|---|---|
| `--version` | Print version and exit. |
| `-h, --help` | Per-command help. |

---

## `verify` — verify a provider's model against a reference

| Flag | Type | Default | Required | Notes |
|---|---|---|---|---|
| `--base-url` | str | — | ✅ | Provider OpenAI-compatible base URL. |
| `--api-key-env` | str | `""` | — | Name of env var holding the API key. |
| `--model` | str | — | ✅ | Model id to verify. |
| `--reference` | path | — | one of | Reference fingerprint JSON file. |
| `--ref-base-url` | str | — | one of | Live cross-reference endpoint. |
| `--ref-model` | str | — | with ref-base-url | Model id at the reference endpoint. |
| `--ref-api-key-env` | str | `""` | — | Env var name for the reference key. |
| `--ref-dir` | path | `refs` | — | Directory for auto reference lookup. |
| `--samples` | int | `25` | — | Samples per probe (≥25; 50+ for critical). |
| `--max-tokens` | int | `16` | — | Max completion tokens. |
| `--temperature` | float | `1.0` | — | **Keep at 1.0** — lower destroys signal. |
| `--reasoning` | on\|off | `off` | — | Suppress reasoning fields when off. |
| `--probes` | id… | all | — | Subset: `num100 num1000 color coin letter weekday month dice`. |
| `--report` | path | — | — | Write a standalone HTML report. |
| `--config` | path | — | — | YAML config (overrides flags where set). |
| `--extra-body` | JSON | `""` | — | JSON object merged into every request body (provider-specific fields, e.g. `{"venice_parameters":{"include_venice_system_prompt":false}}`). |
| `--rate-limit-rpm` | int | — | — | Proactive throttle: cap outgoing requests at this many per minute (e.g. 55 under Venice L-tier 60 RPM). On 429 the client honors `Retry-After` / `x-ratelimit-reset-requests` automatically. |
| `--db` | path | `$LFV_DB_PATH` or `~/.llm-fingerprint/history.db` | — | History DB path. |
| `--no-history` | flag | off | — | Do not record this run. |
| `--save-raw` | flag | off | — | Store per-sample raw answers. |
| `--redact-raw` | flag | off | — | With `--save-raw`, replace raw text with `<redacted>`. |

**stdout JSON** (compact contract — no raw/distributions):

```json
{
  "model": "claude-opus-4-8",
  "base_url": "https://api.x.com/v1",
  "samples": 25,
  "jsd_vs_reference": { "num100": 0.12, "color": 0.21 },
  "jsd_mean": 0.147,
  "verdict": "MATCH",
  "forensics": {
    "completion_tokens_mean": 3.2, "completion_tokens_max": 8,
    "prompt_tokens_mean": 14.5, "latency_mean_s": 0.42,
    "split_half_jsd": 0.061, "uniq_ratio_mean": 0.78,
    "flags": []
  },
  "warnings": [],
  "reference_model": "claude-opus-4-8",
  "reference_source": "file:./refs/claude-opus-4-8.json",
  "temperature": 1.0,
  "reasoning": "off"
}
```

---

## `collect` — collect a reference fingerprint

| Flag | Type | Default | Required |
|---|---|---|---|
| `--base-url` | str | — | ✅ |
| `--api-key-env` | str | `""` | — |
| `--model` | str | — | ✅ |
| `--out` | path | — | ✅ (unless `--dry-run`) |
| `--samples` | int | `25` | — |
| `--max-tokens` | int | `16` | — |
| `--temperature` | float | `1.0` | — |
| `--reasoning` | on\|off | `off` | — |
| `--probes` | id… | all | — |
| `--extra-body` | JSON | `""` | — | JSON object merged into every request body (provider-specific fields). |
| `--rate-limit-rpm` | int | — | — | Proactive throttle (RPM cap); see `verify`. |
| `--dry-run` | flag | off | — | Estimate dollar + token cost without any API calls, then exit. |
| `--models-file` | path | — | — | Saved `GET /models` response for auto-resolving pricing in `--dry-run`. |
| `--price-in` | float | — | — | Override USD per 1M input tokens (for `--dry-run`). |
| `--price-out` | float | — | — | Override USD per 1M output tokens (for `--dry-run`). |
| `--num-models` | int | `1` | — | Scale the `--dry-run` estimate across this many models. |

**stdout JSON**: `{"reference_path": "./refs/M.json", "model": "M"}`

**`--dry-run` stdout JSON** (cost estimate, no API calls):

```json
{
  "dry_run": true,
  "per_model": {
    "model": "openai-gpt-56-sol", "samples": 50, "num_probes": 8, "requests": 400,
    "est_input_tokens": 9600, "est_output_tokens": 51200, "est_total_tokens": 60800,
    "cost_usd": 1.98, "input_cost_usd": 0.06, "output_cost_usd": 1.92,
    "pricing": {"input_per_mtok": 6.25, "output_per_mtok": 37.5, "source": "/models"},
    "notes": ["output bounded by max_tokens=128 (upper bound; real spend usually lower)"]
  },
  "num_models": 1,
  "totals": {"requests": 400, "est_input_tokens": 9600, "est_output_tokens": 51200, "est_total_tokens": 60800, "cost_usd": 1.98},
  "note": "estimate is an upper bound (output bounded by max_tokens). A verify run has the same shape; collect+verify total = 2x per-model cost."
}
```

`cost_usd` is `null` when pricing can't be resolved (no `--models-file`, no
`--price-in/out`); the estimate is still useful for token budgeting.

**Reference file format** (JSON):

```json
{
  "model": "claude-opus-4-8",
  "base_url": "https://api.anthropic.com/v1/chat/completions",
  "samples": 50,
  "temperature": 1.0,
  "max_tokens": 16,
  "probes": ["num100", "color", "..."],
  "created_at": "2026-07-27T00:00:00+00:00",
  "notes": "",
  "distributions": { "num100": {"047": 8, "042": 4}, "color": {"blue": 6} }
}
```

---

## `audit` — batch-audit a provider's catalog

| Flag | Type | Default | Required |
|---|---|---|---|
| `--base-url` | str | — | ✅ |
| `--api-key-env` | str | `""` | — |
| `--models-file` | path | — | one of |
| `--reference-dir` | path | `refs` | — |
| `--report` | path | — | — | `.html` or `.json`. |
| `--samples` | int | `25` | — |
| `--max-tokens` | int | `16` | — |
| `--temperature` | float | `1.0` | — |
| `--reasoning` | on\|off | `off` | — |
| `--config` | path | — | one of |
| `--extra-body` | JSON | `""` | — | JSON object merged into every request body (provider-specific fields). |
| `--rate-limit-rpm` | int | — | — | Proactive throttle (RPM cap); see `verify`. |
| `--db` / `--no-history` / `--save-raw` / `--redact-raw` | — | — | (same as `verify`) |

**stdout JSON** (summary):

```json
{
  "total": 66, "match": 4, "uncertain": 12, "mismatch": 50,
  "rows": [ {"model": "...", "verdict": "MATCH", "jsd_mean": 0.14, "warnings": 0, "reference_model": "..."} ]
}
```

Each individual run is also recorded to the history DB.

---

## `history` — browse & compare past runs

Subcommands. All accept `--db` (history DB path).

### `history list`

| Flag | Type | Default |
|---|---|---|
| `--model` | str | — |
| `--base-url` | str | — |
| `--limit` | int | `25` |

**stdout**: human-readable table (id, created, model, verdict, jsd). Empty →
`{"runs": []}`.

### `history show <run_id>`

| Flag | Type | Default |
|---|---|---|
| `--samples` | flag | off — include captured per-sample rows if present. |

**stdout**: full run JSON (summary + `result` + `distributions` + `warnings`,
plus `samples_raw` when `--samples` and raw was captured).

### `history diff <run_id_a> <run_id_b>`

Recomputes JSD between two stored runs over their saved distributions.

**stdout JSON**:

```json
{
  "run_a": { /* run summary */ },
  "run_b": { /* run summary */ },
  "per_probe_jsd": { "num100": 0.31 },
  "jsd_mean": 0.31,
  "verdict": "UNCERTAIN",
  "probes_only_in_a": [],
  "probes_only_in_b": [],
  "closer_to_reference": "<run_id>"
}
```

`closer_to_reference` = which run had the lower JSD against its own reference
(i.e. looked more genuine). `null` if both equal.

### `history drift`

| Flag | Type | Default |
|---|---|---|
| `--model` | str | — |
| `--base-url` | str | — |
| `--limit` | int | `100` |

**stdout JSON**: `{"series": [ {"id","created_at","jsd_mean","verdict"} ... ]}`
oldest→newest.

---

## History DB schema (for direct SQL / integrations)

SQLite. Default path `~/.llm-fingerprint/history.db` (or `$LFV_DB_PATH`).
Shared by the CLI and the SaaS backend (same file, same tables).

- **`runs`** — one row per verification. Key columns: `id`, `created_at`,
  `model`, `base_url`, `api_key_env` (name only), `samples`, `temperature`,
  `reasoning`, `reference_model`, `reference_source`, `jsd_mean`, `verdict`,
  `result_json` (compact, no raw), `distributions` (JSON, for honest diff),
  `raw_captured` (0/1), `warnings_json`.
- **`run_samples`** — per-sample rows; written only when `--save-raw` was set.
  Columns: `run_id`, `probe_id`, `idx`, `raw`, `canonical`,
  `completion_tokens`, `prompt_tokens`, `latency_s`.

API keys are never stored. With `--redact-raw`, `run_samples.raw` is
`"<redacted>"`.

---

## Probe ids (for `--probes`)

| id | prompt family | strength |
|---|---|---|
| `num100` | random number 1–100 | weak |
| `num1000` | random number 1–1000 | strong |
| `color` | random color | strong |
| `coin` | coin flip | medium |
| `letter` | random letter A–Z | strong |
| `weekday` | random weekday | strong |
| `month` | random month | strong |
| `dice` | roll a d6 | weak |

---

## Verdict thresholds & forensics flags

- **JSD ≤ 0.25** → `MATCH`; **0.25–0.35** → `UNCERTAIN`; **> 0.35** → `MISMATCH`.
- Forensics `flags` (list of human strings, match on keywords):
  - `caching` — one answer dominates at temp=1.0.
  - `hidden system prompt` — reported prompt tokens ≫ expected.
  - `pool of different backends` — high split-half self-JSD.

See [`SKILL.md`](../SKILL.md) for interpretation guidance.

---

## Provider-compatibility notes

The client is built to work across lenient and strict OpenAI-compatible
endpoints without per-provider configuration.

- **Reasoning suppression** (`--reasoning off`): the client injects
  `reasoning_effort`, `thinking`, `reasoning=False`. Lenient endpoints (OpenAI,
  OpenRouter) ignore unknown keys; strict ones (Venice) reject the whole
  request with HTTP 400. The client auto-falls back to a smaller field set and
  caches the working one, so strict providers work transparently.
- **Rate limits**: on 429 the client reads `Retry-After` (seconds) and the
  Venice/LLM-gateway `x-ratelimit-reset-requests` header (Unix timestamp),
  capped at 60s. Use `--rate-limit-rpm` to proactively stay under the ceiling
  (Venice L-tier = 60 RPM; set `--rate-limit-rpm 55`).
- **Provider-specific bodies**: pass arbitrary JSON via `--extra-body`. Venice's
  `{"venice_parameters":{"include_venice_system_prompt":false}}` strips the
  injected ~1800-token system-prompt wrapper so the fingerprint reflects the
  bare model.
- **Reasoning models**: GPT-5.6 / Claude 5 / Gemini 3.x served via Venice
  consume output tokens on hidden reasoning and return an empty `content` at
  the default `--max-tokens 16`. Always collect with
  `--reasoning on --max-tokens 128` for these.
- **Cost preview**: run `collect --dry-run --models-file <saved /models JSON>`
  before spending budget.
