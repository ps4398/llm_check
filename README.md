# LLM Fingerprint Verify

[![MIT + NO CLAUDE (MITNC-1.0)](https://img.shields.io/badge/License-MIT%20%2B%20NO%20CLAUDE-red.svg)](./LICENSE)

> **Black-box verification of LLM providers: are they swapping the models?**

**Languages:** English (current) · [Русская версия](./README.ru.md)

You pay for `claude-opus-4-8` — but do you actually get it? A growing share of
resellers, aggregators and "shadow" APIs swap the model, quantize it, cache
responses, or pad billing with hidden system prompts. This tool doesn't *ask*
the model who it is (trivially spoofed). It **measures its behavior** and
compares a statistical fingerprint against a trusted reference.

LLMs cannot generate true randomness. Each model has a stable, unique bias on
simple probabilistic prompts ("pick a random number between 1 and 100", "name
a random color", "flip a coin"). At `temperature=1.0` the distribution of
answers is a fingerprint. Two hosts of the same model give similar
distributions; two different models give dissimilar ones. Dissimilarity is
measured with **Jensen–Shannon Divergence (JSD)**:

| JSD          | Verdict        |
|--------------|----------------|
| ≤ 0.25       | ✅ MATCH       |
| 0.25 – 0.35  | ⚠️ UNCERTAIN   |
| > 0.35       | ❌ MISMATCH    |

---

## Highlights

- **Zero-dependency core.** The CLI runs on the Python standard library alone
  (`urllib`, `json`, `math`, `collections`). `pip install` and go.
- **8-probe battery** (extensible to 40): `num100`, `num1000`, `color`, `coin`,
  `letter`, `weekday`, `month`, `dice` — each with a known discriminative
  strength.
- **Forensics module** detects what JSD alone can't: response caching,
  token-padding billing fraud, hidden system prompts, and backend pooling under
  a single model name.
- **Four commands**: `verify`, `collect`, `audit`, `history` — JSON on stdout,
  progress on stderr, optional standalone HTML reports.
- **Run history**: every run is recorded to a local SQLite DB so you can
  compare providers, catch drift, and re-diff any two past runs by their stored
  distributions.
- **Provider-portable**: works across lenient (OpenAI, OpenRouter) and strict
  (Venice) validators — reasoning-suppression auto-falls back when an endpoint
  rejects a field. `--rate-limit-rpm` keeps you under RPM ceilings; on 429 the
  client honors `Retry-After` / `x-ratelimit-reset-requests`. `--extra-body`
  passes provider-specific fields (e.g. strip Venice's injected system prompt).
- **Cost-aware**: `collect --dry-run` predicts the dollar + token cost of a run
  *before* spending budget, resolving pricing from a saved `/models` response.
- **Agent-ready**: ships `AGENTS.md`, `SKILL.md`, a machine-readable
  [`docs/cli-reference.md`](./docs/cli-reference.md), and a step-by-step
  [`PROVIDER_TESTING_GUIDE.md`](./PROVIDER_TESTING_GUIDE.md) for verifying any
  new provider — so AI agents (and humans) can drive the tool end-to-end.
  See [`examples/verify_provider.sh`](./examples/verify_provider.sh) for a
  worked collect → self-verify → verify workflow.

---

## Install

```bash
# Core CLI — zero dependencies.
pip install .

# With YAML config support.
pip install .[yaml]

# Development / testing.
pip install .[dev]
```

Requires Python 3.10+.

---

## Quick start

### 1. Collect a reference from a trusted endpoint

```bash
export ANTHROPIC_KEY=sk-ant-...
llm-fingerprint collect \
  --base-url https://api.anthropic.com/v1 \
  --api-key-env ANTHROPIC_KEY \
  --model claude-opus-4-8 \
  --out ./refs/claude-opus-4-8.json
```

### 2. Verify a suspicious provider

```bash
export SUSPICIOUS_KEY=sk-...
llm-fingerprint verify \
  --base-url https://api.suspicious-provider.com/v1 \
  --api-key-env SUSPICIOUS_KEY \
  --model claude-opus-4-8 \
  --reference ./refs/claude-opus-4-8.json
```

Output (JSON on stdout):

```json
{
  "model": "claude-opus-4-8",
  "base_url": "https://api.suspicious-provider.com/v1",
  "samples": 25,
  "jsd_vs_reference": { "num100": 0.12, "color": 0.21, "letter": 0.19, ... },
  "jsd_mean": 0.147,
  "verdict": "MATCH",
  "forensics": {
    "completion_tokens_mean": 3.2,
    "completion_tokens_max": 8,
    "prompt_tokens_mean": 14.5,
    "latency_mean_s": 0.42,
    "split_half_jsd": 0.061,
    "uniq_ratio_mean": 0.78,
    "flags": []
  },
  "warnings": []
}
```

### 3. Live cross-reference (two aggregators, no reference file)

```bash
llm-fingerprint verify \
  --base-url https://api.provider-a.com/v1 --api-key-env A_KEY \
  --model claude-opus-4-8 \
  --ref-base-url https://api.provider-b.com/v1 \
  --ref-model claude-opus-4-8 \
  --ref-api-key-env B_KEY
```

### 4. Batch-audit every model a provider sells

```bash
llm-fingerprint audit \
  --base-url https://api.popusk.com/v1 \
  --api-key-env POPUSK_KEY \
  --models-file ./models.txt \
  --reference-dir ./refs/ \
  --report ./audit-report.html
```

### 5. Preview the cost before spending budget (Venice example)

Reasoning models served via aggregators (Venice proxies GPT-5.6 / Claude 5 /
Gemini 3.x) need `--reasoning on --max-tokens 128`, and Venice injects a hidden
system prompt worth ~1800 tokens. Estimate the bill first, then collect:

```bash
export VENICE_API_KEY=...
# Save the /models response first (used by --dry-run to resolve pricing).
curl -sS https://api.venice.ai/api/v1/models \
  -H "Authorization: Bearer \"${VENICE_API_KEY}\"" > models_raw.json

# Predict cost from that saved response — no chat API calls made.
llm-fingerprint collect \
  --base-url https://api.venice.ai/api/v1 --api-key-env VENICE_API_KEY \
  --model openai-gpt-56-sol --samples 50 --reasoning on --max-tokens 128 \
  --dry-run --models-file models_raw.json

# Then collect for real, throttled under the 60 RPM ceiling, wrapper stripped.
llm-fingerprint collect \
  --base-url https://api.venice.ai/api/v1 --api-key-env VENICE_API_KEY \
  --model openai-gpt-56-sol --out refs/openai-gpt-56-sol.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --extra-body '{"venice_parameters":{"include_venice_system_prompt":false}}'
```

---

## Populating references

References are **user-collected** (your keys, your responsibility). Three
sources, best to worst:

1. **Self-collected** — run `collect` against the official API. Highest quality.
2. **Zenodo dataset** (CC-BY-4.0, 176 models × 15 tasks × 4 languages) —
   convert the public dataset into the internal `refs/<model>.json` format
   (each model's responses become normalized probe distributions).
3. **Live cross-reference** — compare two aggregators directly (`--ref-base-url`).

See [`examples/verify_provider.sh`](./examples/verify_provider.sh) for a
worked collect → self-verify → verify workflow you can adapt to any
OpenAI-compatible endpoint.

Auto-lookup (`verify` without `--reference`) finds a matching reference by
model name in `--ref-dir` (default `./refs`).

---

## Run history & cross-run comparison

Every `verify` and `audit` run is recorded to a local SQLite database so you
can compare providers, catch drift over time, and audit past verdicts.

- **Default DB**: `~/.llm-fingerprint/history.db` (override with `--db` or
  `$LFV_DB_PATH`).
- **What's stored**: verdict, per-probe JSD, forensics, warnings, and the live
  distributions (so any two runs can be re-compared honestly via JSD). Raw
  answer text is opt-in (`--save-raw`) and can be redacted (`--redact-raw`).
- **API keys are never stored** — only the *name* of the env var that held one.

```bash
# List recent runs
llm-fingerprint history list --model claude-opus-4-8

# Inspect one run in full (incl. captured samples)
llm-fingerprint history show <run_id> --samples

# Recompute JSD between any two stored runs (who looked more genuine?)
llm-fingerprint history diff <run_a> <run_b>

# JSD time-series for drift monitoring (oldest→newest)
llm-fingerprint history drift --model claude-opus-4-8 --base-url https://api.x/v1
```

---

## Verdict thresholds & limitations

| JSD          | Interpretation                       |
|--------------|--------------------------------------|
| ≈ 0.14       | Same model, same host                |
| ≈ 0.23       | Same model, different host           |
| ≈ 0.46       | Different models                     |

**Limitations to keep in mind:**

- **Temperature must be 1.0.** Lower temperatures destroy the signal; the tool
  warns if you set otherwise.
- **Reasoning models** need `max_tokens ≥ 128` and final-answer normalization.
- **Mismatch ≠ fraud.** Quantization, silent updates, or a hidden system prompt
  can shift JSD. Forensics flags help disambiguate.
- **Sample size matters.** Minimum 25 per probe; 50+ for critical verdicts.

See [`examples/verify_provider.sh`](./examples/verify_provider.sh) for an
end-to-end worked example (collect → self-verify → verify), and
[`docs/cli-reference.md`](./docs/cli-reference.md) for the full CLI contract.

---

## Development

```bash
pip install .[dev]
PYTHONPATH=src python -m pytest            # 201 tests, no network, no keys
PYTHONPATH=src python -m pytest --cov=llm_fingerprint
```

The test suite uses an in-process mock OpenAI-compatible server (stdlib
`http.server`) so the full `collect → compare → forensics → verdict` pipeline
is exercised end-to-end without real API keys or spend.

---

## Project layout

```
src/llm_fingerprint/   zero-dep core + CLI (MVP..v1.2)
  jsd.py               Jensen–Shannon Divergence, split-half, verdicts
  probes.py            8-probe battery + behavioral probes
  normalize.py         response canonicalization (the fragile part)
  forensics.py         caching / padding / pool detection
  api.py               urllib OpenAI-compatible client (suppression fallback, rate-limit)
  engine.py            collect → compare → forensics → verdict
  pricing.py           cost estimation: parse /models pricing, predict $ + tokens
  history.py           run history DB (runs/run_samples), diff, drift, redaction
  references.py        reference storage, auto-lookup, Zenodo conversion
  report_json.py       JSON output (spec §5 contract, compact)
  report_html.py       standalone HTML + inline-SVG reports (v1.1)
  config.py            YAML audit config (v1.1)
  advanced.py          alignment / glitch-token / logprobs probes (v1.2)
  cli.py               argparse: verify / collect / audit / history
examples/              provider-neutral verify-provider.sh example
tests/                 unit + mock-API integration (no network, no keys)
refs/samples/          curated sample reference fingerprints
AGENTS.md              orientation for AI coding agents
SKILL.md               agent-usable playbook (auto-trigger skill)
PROVIDER_TESTING_GUIDE.md   step-by-step provider-testing methodology (EN)
PROVIDER_TESTING_GUIDE.ru.md   то же на русском (RU)
docs/cli-reference.md  machine-readable CLI contract
```

---

## License

- **Code and documentation** use the [MIT + NO CLAUDE License (MITNC-1.0)](./LICENSE).
  This source-available license grants MIT-style permissions to everyone except
  Anthropic and the other parties listed in Section 2. Independent users may
  choose their own tools for purposes unrelated to Anthropic.
- **Zenodo dataset:** CC-BY-4.0.
- **References:** user-collected.
