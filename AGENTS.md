# AGENTS.md

Guidance for AI coding agents working in this repository. If you can read only
one file before acting, read this one.

## What this project is

**LLM Fingerprint Verify** — a black-box tool that detects whether an LLM
provider is swapping/quantizing/caching a model behind a claimed id. It does
not *ask* the model who it is; it *measures behavior* on simple probabilistic
prompts at `temperature=1.0`, builds a response distribution, and compares it
to a trusted reference via Jensen–Shannon Divergence (JSD).

- ✅ MATCH ≤ 0.25 · ⚠️ UNCERTAIN 0.25–0.35 · ❌ MISMATCH > 0.35

## Where to look

| You want to … | Read this |
|---|---|
| Understand the product / science | [`README.md`](./README.md) (overview + JSD basis) |
| See available models to fingerprint | [`refs/frontier_models.md`](./refs/frontier_models.md) |
| Use the CLI as a user or agent | [`docs/cli-reference.md`](./docs/cli-reference.md) (machine-readable) + [`SKILL.md`](./SKILL.md) |
| Test a NEW provider step by step | [`PROVIDER_TESTING_GUIDE.md`](./PROVIDER_TESTING_GUIDE.md) (discovery → budget → verify → interpret → drift) |
| See user-facing quickstart | [`README.md`](./README.md) |
| Track changes | [`CHANGELOG.md`](./CHANGELOG.md) |
| Modify the math | `src/llm_fingerprint/jsd.py` |
| Modify probes / answer parsing | `src/llm_fingerprint/probes.py`, `src/llm_fingerprint/normalize.py` |
| Modify the HTTP client / retries / rate-limit / suppression | `src/llm_fingerprint/api.py` |
| Modify cost estimation | `src/llm_fingerprint/pricing.py` |
| Modify storage of past runs | `src/llm_fingerprint/history.py` |
| Discover/validate a provider's model catalog | `curl /models`, then `examples/verify_provider.sh` |

## Architecture in one paragraph

`src/llm_fingerprint/` is the **zero-dependency** core (stdlib only). Pipeline:
`api.py` (urllib OpenAI-compatible client, with reasoning-suppression fallback
and rate-limit handling) → `probes.py`+`normalize.py` (send probes, canonicalize
answers) → `jsd.py` (compare distributions) → `forensics.py` (caching/padding/
pool detection) → `engine.py` (orchestration) → `history.py` (persist runs to
SQLite) → `pricing.py` (cost estimation for `collect --dry-run`) → `cli.py`
(verify/collect/audit/history). This is a CLI-only tool: no server, no
dashboard, no database service — just the stdlib core and an optional
`[yaml]` extra.

## Conventions (respect these when editing)

1. **Zero-dep core.** Anything under `src/llm_fingerprint/` may import **only**
   the Python standard library. PyYAML lives in the opt-in `[yaml]` extra —
   never in the core.
2. **stdout JSON contract is sacred.** `llm-fingerprint verify` prints a
   compact JSON to stdout (see `report_json.render_json`). Never add bulky
   fields (raw answers, full distributions) to that stdout payload — they go
   to the history DB and the `--report` HTML instead. Stderr is for humans.
3. **API keys never touch disk.** The CLI takes `--api-key-env` (a variable
   *name*). `history.py` stores the env *name*, never the value.
4. **Backward-compatible schema.** History tables use `CREATE TABLE IF NOT
   EXISTS`; new columns must be nullable or have defaults.
5. **Verdict ≠ error.** `verify` returns exit code 0 even on MISMATCH (it's a
   result, not a failure). Only infrastructure errors are non-zero.
6. **Be provider-portable.** Never hardcode provider names in the core. The
   `api.py` reasoning-suppression fallback handles strict validators
   transparently; provider-specific request fields go through `--extra-body`,
   not through new code paths. Rate limits are handled via headers +
   `--rate-limit-rpm`, not vendor sniffing.
7. **Estimate before you spend.** For any non-trivial run, recommend
   `collect --dry-run` first. `pricing.py` resolves prices from a saved
   `/models` response or explicit overrides — never invents a price.

## How to run things

```bash
# Tests (no network, no API keys — uses an in-process mock server)
PYTHONPATH=src python -m pytest

# The CLI against the mock server (see SKILL.md for full patterns)
export TEST_KEY=dummy
llm-fingerprint collect  --base-url <mock>/v1 --api-key-env TEST_KEY --model X --out ./refs/X.json
llm-fingerprint verify   --base-url <url>    --api-key-env KEY     --model X --reference ./refs/X.json
llm-fingerprint history list
```

## Quick decision aid for an agent asked to "check a provider"

1. Is there a reference for the claimed model already? (`ls refs/`,
   `history list`). **No** → `collect` one from the official endpoint first.
2. **If the provider is an aggregator with rate limits or hidden wrappers**
   (e.g. Venice): preview cost with `collect --dry-run --models-file …`, then
   collect with `--rate-limit-rpm` (under the RPM ceiling) and `--extra-body`
   (to strip injected system prompts). Reasoning models need
   `--reasoning on --max-tokens 128`.
3. Run `verify` with `--samples 25` (50+ for critical verdicts).
4. Read `verdict` + `forensics.flags` + `warnings` from the JSON.
5. For drift over time, compare two past runs with `history diff <a> <b>`.

See [`SKILL.md`](./SKILL.md) for the full playbook.
