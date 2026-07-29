#!/usr/bin/env bash
# ============================================================================
# verify_provider.sh — end-to-end provider verification workflow
# ============================================================================
#
# A provider-neutral example of how to use the `llm-fingerprint` CLI to answer
# the question: "Is the provider actually serving the model it claims?"
#
# Workflow:
#   1. DISCOVER   — list the provider's model catalog via GET /models.
#   2. BUDGET     — preview the dollar + token cost before spending anything.
#   3. COLLECT    — build a trusted reference fingerprint from the OFFICIAL
#                   endpoint (the model's true source).
#   4. SELF-VERIFY— sanity check: the reference must match itself (MATCH).
#   5. VERIFY     — measure the provider under suspicion against the reference.
#   6. INTERPRET  — parse verdict / JSD / forensics flags from the JSON output.
#
# Nothing here is provider-specific. Point it at any OpenAI-compatible endpoint
# (official API, aggregator, reseller, "shadow" API). The CLI never reads key
# VALUES from disk — only the NAME of the env var holding one.
#
# ----------------------------------------------------------------------------
# Usage:
#   export OPENAI_API_KEY=sk-...        # key for the OFFICIAL endpoint
#   export SUSPECT_API_KEY=sk-...       # key for the endpoint under test
#   bash examples/verify_provider.sh
#
# All knobs below are environment-overridable, so you can loop this over many
# models/providers from a CI job without editing the script.
# ============================================================================

set -uo pipefail

# --- Configuration (override via env) ---------------------------------------
# The model id you are paying for. Must exist in BOTH catalogs.
MODEL="${MODEL:-claude-opus-4-8}"

# OFFICIAL endpoint (the model's true source) — used to build the reference.
REF_BASE_URL="${REF_BASE_URL:-https://api.anthropic.com/v1}"
REF_KEY_ENV="${REF_KEY_ENV:-ANTHROPIC_API_KEY}"

# Endpoint under suspicion (reseller / aggregator / "shadow" API).
SUSPECT_BASE_URL="${SUSPECT_BASE_URL:-https://reseller.example.com/v1}"
SUSPECT_KEY_ENV="${SUSPECT_KEY_ENV:-SUSPECT_API_KEY}"

# Sampling. 25 is the minimum; use 50+ for verdicts you need to trust.
SAMPLES="${SAMPLES:-50}"
# Reasoning models (o1/claude-thinking/gemini-thinking/...) need this on and a
# larger max-tokens budget so the final answer clears the CoT. Plain chat models
# leave REASONING=off, MAX_TOKENS=16.
REASONING="${REASONING:-off}"
MAX_TOKENS="${MAX_TOKENS:-16}"
# If the provider injects a system prompt you want to strip, or needs any other
# provider-specific request field, pass it as JSON here. Example (Venice):
#   EXTRA_BODY='{"venice_parameters":{"include_venice_system_prompt":false}}'
EXTRA_BODY="${EXTRA_BODY:-}"
# Stay under the provider's RPM ceiling. 0 = no throttling.
RATE_LIMIT_RPM="${RATE_LIMIT_RPM:-0}"

REFDIR="${REFDIR:-refs}"
REPORT_DIR="${REPORT_DIR:-reports}"

mkdir -p "$REFDIR" "$REPORT_DIR"

# Helper: turn EXTRA_BODY into a CLI flag only when set.
extra_body_flag() {
  if [ -n "$EXTRA_BODY" ]; then echo "--extra-body"; echo "$EXTRA_BODY"; fi
}
rate_flag() {
  if [ "${RATE_LIMIT_RPM:-0}" != "0" ]; then echo "--rate-limit-rpm"; echo "$RATE_LIMIT_RPM"; fi
}

echo "================================================================"
echo " Model:      $MODEL"
echo " Reference:  $REF_BASE_URL  (key env: \$$REF_KEY_ENV)"
echo " Suspect:    $SUSPECT_BASE_URL  (key env: \$$SUSPECT_KEY_ENV)"
echo " Samples:    $SAMPLES  | reasoning: $REASONING | max-tokens: $MAX_TOKENS"
echo "================================================================"

# ----------------------------------------------------------------------------
# 1. DISCOVER — what does the suspect actually advertise?
# ----------------------------------------------------------------------------
echo
echo "[1/6] DISCOVER — suspect catalog (first 10 models):"
curl -sS "$SUSPECT_BASE_URL/models" \
  -H "Authorization: Bearer \"\${$SUSPECT_KEY_ENV}\"" 2>/dev/null \
  | python -c "import sys,json; d=json.load(sys.stdin); [print('   -', m['id']) for m in d.get('data',[])[:10]]" \
  2>/dev/null || echo "   (could not fetch /models — some providers hide it)"

# ----------------------------------------------------------------------------
# 2. BUDGET — estimate cost BEFORE spending. No API calls are made.
# ----------------------------------------------------------------------------
echo
echo "[2/6] BUDGET — dry-run cost estimate (no calls made):"
llm-fingerprint collect \
  --base-url "$SUSPECT_BASE_URL" --api-key-env "$SUSPECT_KEY_ENV" \
  --model "$MODEL" --samples "$SAMPLES" \
  --dry-run 2>&1 | sed 's/^/   /' || true

# ----------------------------------------------------------------------------
# 3. COLLECT — trusted reference from the OFFICIAL endpoint.
# ----------------------------------------------------------------------------
REF="$REFDIR/$MODEL.json"
echo
echo "[3/6] COLLECT reference -> $REF"
if [ -f "$REF" ]; then
  echo "   (reference already exists; reusing. Delete it to re-collect.)"
else
  llm-fingerprint collect \
    --base-url "$REF_BASE_URL" --api-key-env "$REF_KEY_ENV" \
    --model "$MODEL" --out "$REF" \
    --samples "$SAMPLES" --reasoning "$REASONING" --max-tokens "$MAX_TOKENS" \
    $(rate_flag) $(extra_body_flag)
fi

# ----------------------------------------------------------------------------
# 4. SELF-VERIFY — the reference must match itself. If it doesn't, the
#    fingerprint is untrustworthy and every later verdict is meaningless.
# ----------------------------------------------------------------------------
echo
echo "[4/6] SELF-VERIFY (sanity: reference vs official endpoint, expect MATCH)"
llm-fingerprint verify \
  --base-url "$REF_BASE_URL" --api-key-env "$REF_KEY_ENV" \
  --model "$MODEL" --reference "$REF" \
  --samples "$SAMPLES" --reasoning "$REASONING" --max-tokens "$MAX_TOKENS" \
  $(rate_flag) $(extra_body_flag) \
  --report "$REPORT_DIR/${MODEL}_selfcheck.html" \
  2>/dev/null | python -c "
import sys, json
d = json.load(sys.stdin)
f = d.get('forensics', {})
print(f\"   verdict={d['verdict']:9s} jsd={d['jsd_mean']:.3f}  flags={f.get('flags', [])}\")
" || echo "   (self-verify failed — check keys/endpoint)"

# ----------------------------------------------------------------------------
# 5. VERIFY — the actual test: suspect endpoint against the trusted reference.
# ----------------------------------------------------------------------------
echo
echo "[5/6] VERIFY — suspect endpoint vs reference"
llm-fingerprint verify \
  --base-url "$SUSPECT_BASE_URL" --api-key-env "$SUSPECT_KEY_ENV" \
  --model "$MODEL" --reference "$REF" \
  --samples "$SAMPLES" --reasoning "$REASONING" --max-tokens "$MAX_TOKENS" \
  $(rate_flag) $(extra_body_flag) \
  --report "$REPORT_DIR/${MODEL}_suspect.html" \
  --save-raw --redact-raw \
  2>/dev/null | python -c "
import sys, json
d = json.load(sys.stdin)
f = d.get('forensics', {})
print(f\"   verdict={d['verdict']:9s} jsd={d['jsd_mean']:.3f}  prompt_tok={f.get('prompt_tokens_mean', 0):.0f}\")
print(f\"   flags   ={f.get('flags', [])}\")
print(f\"   warnings={d.get('warnings', [])}  ref_model={d.get('reference_model', '?')}\")
" || echo "   (verify failed — check keys/endpoint)"

# ----------------------------------------------------------------------------
# 6. INTERPRET — how to read the verdict + forensics flags.
# ----------------------------------------------------------------------------
cat <<'INTERPRET'

[6/6] INTERPRET
   Verdict thresholds (JSD):
     MATCH     <= 0.25   same model (genuine)
     UNCERTAIN  0.25-0.35 inconclusive — raise --samples and re-run
     MISMATCH  >  0.35   different model (likely swapped/quantized)

   Forensics flags — what JSD alone can't tell you:
     cache_hit        identical/low-variance answers => responses are cached
     padding          prompt_tokens_mean >> expected => hidden system prompt
                       padding the bill
     pool             one backend serves several "different" model names
     suppressed       reasoning was suppressed mid-generation

   Next steps:
     - UNCERTAIN?      rerun with --samples 50 (100 for critical verdicts)
     - drift over time: llm-fingerprint history drift --model "$MODEL"
     - compare two runs: llm-fingerprint history diff <run_a> <run_b>

   HTML reports written to: reports/${MODEL}_selfcheck.html, _suspect.html
INTERPRET
