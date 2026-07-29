# Guide: testing a new LLM provider

**A detailed black-box verification methodology — from discovery to verdict.**

For an operator or AI agent who is verifying a suspect provider (reseller,
aggregator, "shadow" API) for the first time and wants a sound, reproducible
result.

**Languages:** English (current) · [Русская версия](./PROVIDER_TESTING_GUIDE.ru.md)

> **This project's trusted baseline is Venice.ai.** Venice proxies the
> proprietary frontier models of three labs (OpenAI GPT-5.6, Anthropic Claude,
> Google Gemini), and we treat it as the reference source for fingerprints: it
> is a relatively large public service that values its reputation and is
> therefore not incentivized to swap/quantize/cache models behind the user's
> back. References collected from Venice are validated (self-verify) and can be
> used as ground truth for verifying **any other** provider that claims the
> same models. The repository ships no ready-made references — you collect
> them yourself with your own keys (see Phase 0.3); `refs/samples/` contains a
> few demo references as a format example.

---

## Table of contents

1. [When to use this guide](#1-when-to-use-this-guide)
2. [What you get out](#2-what-you-get-out)
3. [Prerequisites](#3-prerequisites)
4. [Phase 0 — Preparation](#phase-0--preparation)
5. [Phase 1 — Discovery: what the provider actually serves](#phase-1--discovery-what-the-provider-actually-serves)
6. [Phase 2 — Budget: cost estimation before you run](#phase-2--budget-cost-estimation-before-you-run)
7. [Phase 3 — Verification](#phase-3--verification)
8. [Phase 4 — Interpreting the verdict](#phase-4--interpreting-the-verdict)
9. [Phase 5 — Drift monitoring](#phase-5--drift-monitoring)
10. [Flag cheat sheet](#flag-cheat-sheet)
11. [Typical scenarios](#typical-scenarios)
12. [Common mistakes](#common-mistakes)

---

## 1. When to use this guide

Use it when you need to answer any of:

- "Is provider X honest? Is it actually serving `claude-opus-5` as claimed?"
- "Two providers A and B claim the same model — which one (if any) is swapping?"
- "The provider was fine a month ago — did it silently change the model (drift)?"
- "A catalog of 50 models — which are real and which are dummies?"

**Do not use it** if your goal is to ask the model "who are you?" (trivially
spoofed by a system prompt), compare latency alone, or trust the `model` field
in the response (fully controlled by the provider). The method measures
**behavior**, not self-identification.

## 2. What you get out

- A **verdict** per verified model: `MATCH` / `UNCERTAIN` / `MISMATCH` with a
  numeric JSD (Jensen–Shannon Divergence ∈ [0,1]).
- **Forensics flags** — *why* a MISMATCH might have arisen: response caching,
  a hidden system prompt (billing padding), a pool of backends under one name.
- **Reproducible artifacts**: the JSON verdict on stdout, an HTML report, and a
  row in the local history DB (for later diffing and drift monitoring).

Everything is stored locally; keys are **never** written to disk.

## 3. Prerequisites

- The CLI installed: `pip install .` (or `pip install -e .` for development).
- An offline smoke test: `PYTHONPATH=src python -m pytest` (201 tests).
- **A reference for the target model.** References are not shipped in the
  repository — you collect them yourself with your keys from a trusted endpoint
  (see Phase 0.3). The reference format is shown on the demo files in
  `refs/samples/`.

**Recommended frontier-model reference pool** (collect references for the ones
you plan to test; the full list is in
[`refs/frontier_models.md`](./refs/frontier_models.md)):

| Lab | Models |
|---|---|
| OpenAI | GPT-5.6 Sol / Terra / Luna, GPT-OSS 120B |
| Anthropic | Claude Opus 5 / Sonnet 5, Claude Opus 4.8 / Sonnet 4.6 |
| Google | Gemini 3.6 / 3.5 Flash, Gemini 3.5 Flash-Lite |
| xAI | Grok 4.5 |
| Moonshot | Kimi K3 |
| Z.ai | GLM 5.2 |
| Alibaba | Qwen3-6-35B-A3B |

---

## Phase 0 — Preparation

### 0.1. Set the suspect provider's key in env

The key is **never** passed as an argument or written to a file — only the env
variable *name*. This is the project convention (see AGENTS.md §3).

```bash
export SUSPECT_KEY=sk-...        # the suspect provider's key
export VENICE_API_KEY=sk-...     # only if you need to (re)collect a reference
export LFV_DB_PATH=$(pwd)/refs/history.db   # shared run DB (optional)
```

Check the key is set without printing it:
```bash
echo "${SUSPECT_KEY:+set}"
```

### 0.2. Determine the provider's base URL

It must be OpenAI-compatible and end in `/v1` (or equivalent). The client
normalizes the URL automatically: given `https://api.x.com/v1`, the request
goes to `https://api.x.com/v1/chat/completions`.

```bash
SUSPECT_URL=https://api.suspect-provider.com/v1
```

### 0.3. (If needed) Collect a reference from a trusted endpoint

If you don't yet have a reference for the target model, collect one from the
**official** or most-trusted endpoint (for frontier models that's Venice — see
the intro).

```bash
llm-fingerprint collect \
  --base-url https://api.venice.ai/api/v1 --api-key-env VENICE_API_KEY \
  --model <model-id> --out refs/<model-id>.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --extra-body '{"venice_parameters":{"include_venice_system_prompt":false}}'
```

**Strengthening a reference via pooling.** A reference is more reliable if you
collect two independent ~50-sample measurements (`collect` + `self-verify`) and
merge their distributions into a single ~100-answer reference. This halves the
reference variance and gives a more robust baseline. You can merge them by
summing the probe distributions by hand (the reference format is a simple JSON
with `distributions`, `samples`, `probes` fields; see `refs/samples/` for an
example).

> **Why exactly these flags for Venice references**: frontier models are
> reasoning models (need `max_tokens≥128`), Venice injects a hidden prompt
> (need `--extra-body` to disable it), and the L-tier limit is 60 RPM (need
> `--rate-limit-rpm 55`). See [`refs/frontier_models.md`](./refs/frontier_models.md)
> for the ready-to-use `collect` commands and the reasoning-models note.

---

## Phase 1 — Discovery: what the provider actually serves

Before spending budget on a full verify, confirm the provider actually serves
the claimed model and in what form. **Cheap: 1 request per model.**

### 1.1. Get the model catalog

If the provider exposes `GET /models`, fetch the catalog with a plain request:

```bash
curl -sS "$SUSPECT_URL/models" \
  -H "Authorization: Bearer \"${SUSPECT_KEY}\"" \
  | python -c "import sys,json; d=json.load(sys.stdin); [print(m['id']) for m in d.get('data',[])]" \
  > models.txt
```

Filter text chat models by hand (drop embedding/image/tts).

### 1.2. Smoke-test each candidate model

Send one probe and check that you get HTTP 200 + non-empty `content`. This
filters out 404s, "coming soon", and models in the wrong mode **before**
spending budget on 200–400 requests. One request per model:

```bash
curl -sS "$SUSPECT_URL/chat/completions" \
  -H "Authorization: Bearer \"${SUSPECT_KEY}\"" \
  -H "Content-Type: application/json" \
  -d '{"model":"<id>","messages":[{"role":"user","content":"ping"}],"max_tokens":8}' \
  | python -c "import sys,json; d=json.load(sys.stdin); print('OK' if d.get('choices') else 'EMPTY', d.get('choices',[{}])[0].get('message',{}).get('content',''))"
```

**Pass criterion:** `OK`, status 200, an answer is present. If the provider
requires special fields (like Venice's `venice_parameters`), the smoke test
doesn't account for that yet; use it as a first filter and apply precise
settings in Phase 3.

### 1.3. Pin down the scope

Write down the list of models you'll verify and map them to the references:

```
provider model          →  reference
foo-claude-opus-5       →  refs/claude-opus-5.json
foo-gpt-5.6             →  refs/openai-gpt-56-sol.json
...
```

If the provider's model IDs differ from Venice's (which is typical), that's
fine — `verify` compares by **behavior**, not by ID. What matters is that both
sides serve the same underlying model.

---

## Phase 2 — Budget: cost estimation before you run

**Never launch a paid verify without estimating the bill.** Use a dry-run.

```bash
llm-fingerprint collect \
  --base-url $SUSPECT_URL \
  --model <suspect-model-id> \
  --samples 50 --reasoning on --max-tokens 128 \
  --dry-run --models-file refs/suspect/_models_raw.json
# or with explicit prices, if /models doesn't return them:
#   --price-in 5 --price-out 25
```

On stdout — a JSON token and dollar forecast (an upper bound, since output is
capped by `max_tokens`); on stderr — a human-readable report.

**Empirical reference points** (indicative, at frontier-model pricing):

| Mode | Requests per model | Typical cost (collect+verify) |
|---|---|---|
| 8-probe × 50 samples | 400 | $0.3–4.0 depending on the model |
| 4-probe × 50 samples | 200 | half the price, often a stronger signal |

**Choosing a probe battery** (see the study §3.5): for most checks the 4 strong
probes `num1000 letter color month` are enough — they carry ~80% of the
discriminative signal and **amplify** JSD by 45% relative to the full battery,
while requiring half the requests. The full battery is only needed for maximum
sensitivity to close tiers (Sol↔Luna) at an elevated sample count.

---

## Phase 3 — Verification

### 3.1. Basic verify of a single model

```bash
llm-fingerprint verify \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --model <suspect-model-id> \
  --reference refs/<model-id>.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --extra-body '<provider-specific JSON if needed>' \
  --report reports/suspect/<model>_verify.html \
  --save-raw --redact-raw
```

- `--reference` — path to the trusted reference (or omit it and place
  references in `--ref-dir refs`; then auto-lookup by model name applies).
- `--rate-limit-rpm` — proactive throttle. Set it **below** the provider's RPM
  limit (Venice L-tier 60 → 55). On 429 the client reads `Retry-After` itself.
- `--extra-body` — only if the provider requires special fields. For Venice
  that's disabling the hidden prompt; for a suspect provider it's usually not
  needed — you measure it "as is".
- `--save-raw --redact-raw` — store answers for audit, masking the raw text
  (for a shared DB). Canonical keys are kept, raw text is not.
- `--reasoning on --max-tokens 128` — mandatory for reasoning models (all
  Venice frontier models). Otherwise `content` is empty and the distribution is
  sparse.

### 3.2. Auto-lookup (without an explicit --reference)

If the references live in `refs/` and the provider's model is named the same
as at the reference source, you can omit `--reference`:

```bash
llm-fingerprint verify \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --model claude-opus-5 \
  --ref-dir refs \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55
# it will find refs/claude-opus-5.json on its own
```

### 3.3. Comparing two providers directly (no reference file)

If you have two providers A and B and neither has a reference, compare them
live against each other (live cross-reference):

```bash
llm-fingerprint verify \
  --base-url https://api.provider-a.com/v1 --api-key-env A_KEY \
  --model <id> \
  --ref-base-url https://api.provider-b.com/v1 --ref-model <id> \
  --ref-api-key-env B_KEY \
  --samples 50 --reasoning on --max-tokens 128
```

**Caveat:** a low JSD here means "both are the same" — but the same *genuine*
**or** the same *fake*. For an unambiguous conclusion you need a third, trusted
reference (Venice).

### 3.4. Batch-audit of a provider's catalog

Verify all models from `models.txt` at once (one id per line, `#` for comments):

```bash
llm-fingerprint audit \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --models-file models.txt \
  --reference-dir refs \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --report reports/suspect/audit.html
```

On stdout — a summary `{"total":N,"match":N,"uncertain":N,"mismatch":N,"rows":[...]}`;
each run is recorded separately in the history DB.

---

## Phase 4 — Interpreting the verdict

### 4.1. Reading the JSON verdict

```json
{
  "verdict": "MISMATCH",
  "jsd_mean": 0.41,
  "jsd_vs_reference": {"num1000": 0.62, "color": 0.48, ...},
  "forensics": {
    "prompt_tokens_mean": 1820,
    "completion_tokens_mean": 12.0,
    "split_half_jsd": 0.08,
    "uniq_ratio_mean": 0.71,
    "flags": ["reported prompt tokens (1820) >> expected (14) -> hidden system prompt"]
  },
  "warnings": []
}
```

| Field | Meaning | What to look at |
|---|---|---|
| `verdict` | MATCH / UNCERTAIN / MISMATCH | The main signal. |
| `jsd_mean` | Mean JSD vs the reference | The number behind the verdict. |
| `jsd_vs_reference` | JSD per probe | Which probes diverged — a hint at "what exactly" differs. |
| `forensics.flags` | List of strings | **Read them.** They explain *why* MISMATCH. |
| `warnings` | Caveats | E.g. `temperature != 1.0`, low samples. |

### 4.2. Verdict thresholds

| JSD | Verdict | Interpretation |
|---|---|---|
| ≤ 0.25 | ✅ **MATCH** | Behavior matches the reference. No substitution detected. |
| 0.25 – 0.35 | ⚠️ **UNCERTAIN** | Inconclusive. Raise samples to 100+, re-check. |
| > 0.35 | ❌ **MISMATCH** | Strong evidence of substitution/quantization/drift. Read the flags. |

### 4.3. Forensics flags and what they mean

- `low uniqueness (...) -> likely caching` — on some probe a single answer
  dominates. **Contextual:** if the reference behaves the same way (e.g.
  GPT-5.6 Sol always answers "q" on letter) — that's normal model determinism,
  not caching. If the determinism appears **only at the suspect** — possible
  cache.
- `reported prompt tokens (N) >> expected (M) -> hidden system prompt` — the
  provider injects its own prompt. That's billing padding or a wrapper (like
  Venice's, but Venice disables it via `--extra-body`; at the suspect you
  measure it as is).
- `high split-half JSD (...) -> possible pool of different backends` — the
  model's answers are unstable between the first and second half of the sample.
  Possibly a pool of different models under one ID.

### 4.4. What each verdict says

- **MATCH** → "The provider's answers match the reference fingerprint. No
  signs of substitution at this time." **Caveat:** this is not proof of
  authenticity — a sophisticated clone can imitate a distribution. But for
  most practical cases it's a reliable signal.
- **UNCERTAIN** → "Inconclusive. Re-run with `--samples 100` and focus on the
  strong probes (`--probes num1000 letter color month`). Collect a fresh
  reference if possible."
- **MISMATCH** → "Strong evidence that the served model differs from the
  claimed one. Read `forensics.flags` to distinguish fraud
  (cache/pool/padding) from benign causes (quantization, silent update, hidden
  prompt)."

**Always state the caveat:** MISMATCH ≠ fraud. Quantization, silent updates,
or a prompt injection can shift JSD without anyone deceiving you.

---

## Phase 5 — Drift monitoring

A verdict can change over time (a silent model update). The history DB stores
every run and lets you catch drift.

```bash
# All runs of one model at one provider
llm-fingerprint history list --model <id> --base-url $SUSPECT_URL

# Full breakdown of one run (with raw answers, if --save-raw was used)
llm-fingerprint history show <run_id> --samples

# Recompute JSD between any two past runs (which looked "genuine"?)
llm-fingerprint history diff <run_a> <run_b>

# JSD time series for drift monitoring (oldest→newest)
llm-fingerprint history drift --model <id> --base-url $SUSPECT_URL
```

For production monitoring, set up a periodic verify run (via cron or any task
scheduler) and watch the `history drift` series: a JSD jump or a verdict flip
to MISMATCH is a trigger to investigate.

---

## Flag cheat sheet

| Flag | Type | Default | Purpose |
|---|---|---|---|
| `--base-url` | str | — | Provider URL (ends in `/v1`). |
| `--api-key-env` | str | `""` | The **name** of the env var holding the key (not the key). |
| `--model` | str | — | Model id at the provider under test. |
| `--reference` | path | — | Reference file (`refs/<model>.json`). |
| `--ref-dir` | path | `refs` | Directory for reference auto-lookup. |
| `--samples` | int | 25 | Samples per probe. **50+** for critical verdicts. |
| `--probes` | id… | all | Subset: `num1000 letter color month` for a fast/strong check. |
| `--reasoning` | on\|off | off | `on` for reasoning models (all frontier). |
| `--max-tokens` | int | 16 | `128` for reasoning models. |
| `--rate-limit-rpm` | int | — | Proactive throttle (Venice L-tier 60 → 55). |
| `--extra-body` | JSON | — | Provider-specific request body fields. |
| `--report` | path | — | HTML report. |
| `--save-raw`/`--redact-raw` | flag | off | Store answers for audit (masking raw text). |
| `--no-history` | flag | off | Don't record the run to the DB. |

The full list is in [docs/cli-reference.md](./docs/cli-reference.md).

---

## Typical scenarios

### Scenario A: "A cheap Claude Opus 5 reseller — is it genuine?"

```bash
export SUSPECT_KEY=sk-cheap-...
llm-fingerprint verify \
  --base-url https://api.cheap-claude.com/v1 --api-key-env SUSPECT_KEY \
  --model claude-opus-5 \
  --reference refs/claude-opus-5.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --probes num1000 letter color month
```

`MATCH` → most likely genuine. `MISMATCH` + a `likely caching` flag → the
reseller may be caching answers. `MISMATCH` + `pool of different backends` → a
random set of models is rotating under one name.

### Scenario B: "Tier substitution — they sell GPT-5.6 Sol but serve Luna"

The GPT-5.6 tiers are close (JSD 0.13–0.36), so you need maximum sensitivity:

```bash
llm-fingerprint verify \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --model openai-gpt-56-sol \
  --reference refs/openai-gpt-56-sol.json \
  --samples 100 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55
# samples=100 (not 50!) + full probe battery (no --probes) for max signal
```

An `UNCERTAIN` here is a serious signal: re-check, and on confirmation demand
an explanation from the provider.

### Scenario C: "Audit a provider's entire catalog"

```bash
# 1. Get the catalog (see Phase 1.1) -> models.txt
curl -sS "$SUSPECT_URL/models" \
  -H "Authorization: Bearer \"${SUSPECT_KEY}\"" \
  | python -c "import sys,json; d=json.load(sys.stdin); [print(m['id']) for m in d.get('data',[])]" \
  > models.txt
# 2. Smoke-test to filter out 404s (see Phase 1.2) for each model in models.txt
# 3. Put the working models in models.txt, then:
llm-fingerprint audit --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --models-file models.txt --reference-dir refs \
  --samples 50 --reasoning on --max-tokens 128 --rate-limit-rpm 55 \
  --report reports/suspect/audit.html
```

The summary shows the MATCH/UNCERTAIN/MISMATCH share across the whole catalog.

---

## Common mistakes

1. **Lowering `temperature` "for determinism".** This **kills** the signal —
   the entire method is built on answer diversity at `temperature=1.0`. Never
   change it unless you understand the consequences.
2. **Taking < 25 samples "for speed".** JSD becomes noisy. Minimum 25, 50+ for
   critical verdicts, 100+ for close tiers.
3. **Forgetting `--reasoning on --max-tokens 128` for a reasoning model.** At
   `max_tokens=16` `content` comes back empty (tokens go into hidden
   reasoning), the distribution is sparse, the verdict is garbage.
4. **Trusting the `model` field in the response.** It's a string fully
   controlled by the provider. The method doesn't read it.
5. **Storing the key in shell history/files.** Only `--api-key-env`. The
   history DB stores the env var *name*, never the value.
6. **Equating MISMATCH with fraud.** It's evidence, not a verdict. Quantization,
   silent updates, hidden prompts are benign causes. Read `forensics.flags` and
   state the caveat.
7. **Not disabling the wrapper when collecting a reference.** If the reference
   was collected with the provider's wrapper active (like Venice without
   `--extra-body`), `prompt_tokens` will be ~1800 instead of ~23 — forensics
   will flag hidden_system_prompt on the reference, which masks the real signal
   on comparison.

---

## See also

- [SKILL.md](./SKILL.md) — the AI agent playbook (auto-trigger skill).
- [docs/cli-reference.md](./docs/cli-reference.md) — machine-readable CLI contract.
- [refs/frontier_models.md](./refs/frontier_models.md) — the reference model
  pool and ready-to-use commands; §4 — Venice mapping and specifics.
- [AGENTS.md](./AGENTS.md) — repository orientation for AI agents.
