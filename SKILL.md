---
name: llm-fingerprint-verify
description: |
  Black-box verification of LLM providers — detect model substitution,
  quantization, response caching, and billing-padding fraud. Use this skill
  when the user wants to check whether a provider/reseller/aggregator is
  actually serving the model it claims, compare two providers, catch silent
  model drift over time, or audit a provider's whole model catalog. Triggers
  on phrases like "is this provider real", "is X swapping models", "verify
  the model", "check provider authenticity", "model drift", "compare
  aggregators", "audit provider catalog".
version: 1.1.0
license: LicenseRef-MITNC-1.0
---

# Skill: LLM Fingerprint Verify

You are an AI agent. This file tells you how to use the `llm-fingerprint` CLI
autonomously. The tool measures an LLM's behavior (not its self-report) and
compares it to a trusted reference fingerprint using Jensen–Shannon Divergence.

## When to use this skill

Use it when the user wants to:

- **Check a provider** before paying for it ("is cheap-claude-api.com real?").
- **Compare two providers** that claim the same model.
- **Catch drift** — a provider that was fine last month but changed.
- **Audit a catalog** — verify many models of one provider at once.
- **Monitor continuously** — set up recurring checks via cron or any task scheduler.

Do **not** use it to: ask a model "who are you?" (trivially spoofed), compare
latency alone, or trust the `model` field in API responses.

## Prerequisites

- The CLI must be installed (`pip install .` from the repo, or on `PATH` as
  `llm-fingerprint`). If not present, tell the user to install it.
- You need **one trusted reference** per model. References are JSON files in
  `./refs/` (or any dir). Best source: collect from the **official** API.

## Core concepts (read once)

- **Probe** — a simple probabilistic prompt ("pick a random number 1–100").
- **Fingerprint** — the distribution of answers across probes at
  `temperature=1.0`. Each model has a stable, unique one.
- **JSD (Jensen–Shannon Divergence)** — distance between two distributions,
  in `[0,1]`. Lower = more similar.
- **Verdict**: `≤0.25 ✅ MATCH` · `0.25–0.35 ⚠️ UNCERTAIN` · `>0.35 ❌ MISMATCH`.
- **Forensics** — secondary signals: caching (one answer dominates),
  hidden-system-prompt padding (reported prompt tokens ≫ sent), backend pool
  (high split-half JSD).
- **History** — every `verify`/`audit` is recorded to a local SQLite DB
  (`~/.llm-fingerprint/history.db` unless `--db`/`$LFV_DB_PATH`) so you can
  diff runs and watch drift over time.

## Decision tree

```
User goal?
├─ "Is provider P serving model M?"
│    1. Reference for M exists in ./refs/ ?  ── no ──▶ collect it first (B)
│    2. verify --base-url P --model M --reference ./refs/M.json   ──▶ (A)
│    3. Read verdict + forensics.flags.                              ──▶ (D)
│
├─ "Compare provider A vs provider B (both claim M)"
│    verify --base-url A --model M --ref-base-url B --ref-model M    ──▶ (A)
│    (low JSD ⇒ both genuine OR both identically fake — needs a 3rd ref to disambiguate)
│
├─ "Has provider P drifted since last week?"
│    history list --model M --base-url P
│    history diff <old_run_id> <new_run_id>   (or run a fresh verify then diff)
│
├─ "Audit every model provider P sells"
│    audit --base-url P --models-file models.txt --reference-dir ./refs  ──▶ (C)
│
└─ "Collect a reference from the official API"
     collect --base-url <official>/v1 --api-key-env OFFICIAL_KEY \
             --model M --out ./refs/M.json                          ──▶ (B)
```

## Patterns (copy-paste ready)

### (A) Verify a provider

```bash
llm-fingerprint verify \
  --base-url https://api.suspicious.com/v1 \
  --api-key-env SUSPICIOUS_KEY \
  --model claude-opus-4-8 \
  --reference ./refs/claude-opus-4-8.json \
  --samples 25
```

- `--api-key-env` takes the **name** of an env var holding the key (never the
  key itself). Set it first: `export SUSPICIOUS_KEY=sk-...`.
- `temperature` defaults to 1.0 — **do not lower it**; it destroys the signal.
- Add `--save-raw` only if you need to audit exact answers later (uses more DB
  space); pair with `--redact-raw` for shared DBs.
- Add `--report out.html` for a human-readable standalone report.

### (B) Collect a reference

```bash
llm-fingerprint collect \
  --base-url https://api.anthropic.com/v1 \
  --api-key-env ANTHROPIC_KEY \
  --model claude-opus-4-8 \
  --out ./refs/claude-opus-4-8.json \
  --samples 50
```

Use the **official** endpoint and a higher sample count (50+) for the
reference — its quality bounds every future verification.

**Aggregators with rate limits / hidden wrappers (e.g. Venice).** Three extra
flags matter:

```bash
# 1. Save /models first (used by --dry-run to resolve pricing):
curl -sS https://api.venice.ai/api/v1/models \
  -H "Authorization: Bearer \"${VENICE_API_KEY}\"" > models_raw.json
# 2. Preview the bill (no chat API calls):
llm-fingerprint collect --base-url https://api.venice.ai/api/v1 \
  --api-key-env VENICE_API_KEY --model openai-gpt-56-sol \
  --samples 50 --reasoning on --max-tokens 128 \
  --dry-run --models-file models_raw.json

# 3. Collect for real, throttled, with the wrapper stripped:
llm-fingerprint collect --base-url https://api.venice.ai/api/v1 \
  --api-key-env VENICE_API_KEY --model openai-gpt-56-sol \
  --out refs/openai-gpt-56-sol.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --extra-body '{"venice_parameters":{"include_venice_system_prompt":false}}'
```

- `--reasoning on --max-tokens 128` — Venice's frontier models (GPT-5.6, Claude
  5, Gemini 3.x) are reasoning models; at `--max-tokens 16` they return an
  empty `content` (tokens go to hidden reasoning) and the distribution is
  unusable.
- `--rate-limit-rpm 55` — stay under Venice's L-tier 60 RPM ceiling. On 429 the
  client also honors `Retry-After` / `x-ratelimit-reset-requests` automatically.
- `--extra-body '{...include_venice_system_prompt:false}'` — strip Venice's
  injected ~1800-token system prompt so the fingerprint reflects the bare model
  (`prompt_tokens` drops from ~1800 to ~23).
- The reasoning-suppression fallback in `api.py` handles Venice's strict
  validation (it rejects `thinking`/`reasoning=False`) transparently — no
  per-provider code needed.

### (C) Batch audit

```bash
llm-fingerprint audit \
  --base-url https://api.provider.com/v1 \
  --api-key-env PROVIDER_KEY \
  --models-file models.txt \
  --reference-dir ./refs \
  --report audit.html
```

`models.txt` is one model id per line (`#` comments allowed). Summary prints
to stdout as `{"match":N,"uncertain":N,"mismatch":N,...}`.

### (D) Reading the result

The JSON on stdout (compact contract) has these fields you must interpret:

| Field | Meaning | Act on |
|---|---|---|
| `verdict` | MATCH / UNCERTAIN / MISMATCH | Primary signal. |
| `jsd_mean` | Mean JSD vs reference | The number behind the verdict. |
| `jsd_vs_reference` | Per-probe JSD | A few high probes hint which behavior diverged. |
| `forensics.flags` | List of forensic warnings | **Read these.** They explain *why* a mismatch happened. |
| `warnings` | Setup caveats | e.g. `temperature != 1.0`, low sample count. |

**Forensics flags you may see:**

- `low uniqueness (...) -> likely caching` — provider returns canned answers.
- `reported prompt tokens (N) >> expected (M) -> hidden system prompt` —
  billing padding / injected wrapper prompt.
- `high split-half JSD (...) -> possible pool of different backends` — the
  "model" is actually a rotating pool of different models.

## Interpreting a verdict for the user

- **MATCH** → "The provider's responses match the reference fingerprint. No
  evidence of substitution at this time." (Still not a proof of genuineness —
  a sophisticated clone could mimic the distribution. Caveat if critical.)
- **UNCERTAIN** → "Inconclusive. Re-run with `--samples 50` and check
  forensics flags. If you can, collect a fresh reference."
- **MISMATCH** → "Strong evidence the served model differs from the claimed
  one. Check `forensics.flags` to distinguish fraud (cache/pool/padding) from
  benign causes (quantization, silent update, hidden system prompt)."

**Always state the limitation**: mismatch ≠ fraud. Quantization, silent
updates, or an injected system prompt can shift JSD without anyone lying.

## History / drift

```bash
llm-fingerprint history list --model claude-opus-4-8
llm-fingerprint history show <run_id> --samples     # full detail incl. raw if captured
llm-fingerprint history diff <run_a> <run_b>        # recompute JSD between any two runs
llm-fingerprint history drift --model M --base-url P # JSD time-series (oldest→newest)
```

- `diff` returns `per_probe_jsd`, `jsd_mean`, `verdict`, and
  `closer_to_reference` (which run looked more genuine).
- Default DB: `~/.llm-fingerprint/history.db`. Override with `--db` or
  `$LFV_DB_PATH`.

## Common mistakes to avoid

1. **Lowering temperature** "to be deterministic" — that's the opposite of
   what you want. Keep it 1.0.
2. **Fewer than 25 samples** to save time — JSD becomes noisy; use 50+ for
   verdicts that trigger real decisions.
3. **Trusting `model` in the response** — it's a string the provider controls.
4. **Storing API keys in command history** — always use `--api-key-env`.
5. **Claiming MISMATCH == fraud** — it's evidence, not proof. Always read
   `forensics.flags` and state the caveat.

## Safety & privacy

- Never echo API keys. Read them from env vars.
- Raw model answers can contain PII / sensitive content. Only use `--save-raw`
  when needed; prefer `--redact-raw` for shared/DB-backed deployments.
- The history DB stores the **name** of the key env var, never its value.

## Quick troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `No reference found for model` | Run `collect` first, or pass `--reference`. |
| `HTTP 401/403` | Wrong/invalid API key env var. |
| `HTTP 400 Unrecognized key 'thinking'` | Strict validator (Venice). The client auto-falls back; if you see this, you're on an old build. |
| `HTTP 429` | Rate limited. Add `--rate-limit-rpm` under the ceiling; the client honors `Retry-After`. Venice L-tier = 60 RPM → use 55. |
| `temperature != 1.0` warning | You (or the provider) overrode temperature; results degraded. |
| Empty / sparse distributions, high drop rate | Reasoning model served via an aggregator returning empty `content` at low `max_tokens`. Use `--reasoning on --max-tokens 128`. (Venice GPT-5.6 returns empty `content` 5/5 at `max_tokens=16`.) |
| `prompt_tokens ≈ 1800` on a short probe | Provider injects a system-prompt wrapper (Venice). Strip it with `--extra-body '{"venice_parameters":{"include_venice_system_prompt":false}}'`. |
| All probes UNCERTAIN | Too few samples, or a reasoning model — try `--reasoning on --max-tokens 128` and `--samples 50`. |
| `low uniqueness -> likely caching` | Provider caches; raise `--samples`, or it's genuinely caching (a fraud signal). |
