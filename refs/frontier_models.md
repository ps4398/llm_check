# Frontier Models for testing (`llm-fingerprint`)

A reference pool of current frontier models for collection (`collect`) and
verification (`verify`). Coverage — **3 models** from each of the three main
Western labs (OpenAI, Anthropic, Google).

**Languages:** English (current) · [Русская версия](./frontier_models.ru.md)

> **Summary date:** 2026-07-28. Data is gathered from primary sources (see
> "Sources"), not from model memory. Model prices and identifiers change
> periodically — before productive use, cross-check against the provider's
> current documentation.

> **Key safety:** the CLI accepts only the **name of an environment variable**
> (`--api-key-env`); the key value is never written to disk and never reaches
> the history DB. The tables below contain only model identifiers and
> endpoints.

---

## 1. OpenAI — the GPT-5.6 family

**Base URL:** `https://api.openai.com/v1` (native OpenAI-compatible endpoint)
**Key:** `OPENAI_API_KEY`

OpenAI's entire current frontier line is three tiers of a single 5.6
generation. This is a convenient trio for checking the "cheap tier passed off
as the flagship" substitution (Sol ↔ Terra ↔ Luna).

| Model | `--model` (API id) | Context | Max output | Price in / out per 1M | AA Index |
|---|---|---|---|---|---|
| GPT-5.6 Sol (flagship) | `gpt-5.6-sol` (alias `gpt-5.6`) | 1.05M | 128K | $5 / $30 | 59 (max) |
| GPT-5.6 Terra (balanced) | `gpt-5.6-terra` | 1.05M | 128K | $2.50 / $15 | 55 (max) |
| GPT-5.6 Luna (budget) | `gpt-5.6-luna` | 1.05M | 128K | $1 / $6 | 51 (max) |

---

## 2. Anthropic — the Claude 5 / Haiku 4.5 family

⚠️ **Important:** the native Anthropic endpoint is **not** OpenAI-compatible.
`llm-fingerprint` speaks the `/v1/chat/completions` protocol, so for Anthropic
use an **OpenAI-compatible gateway** (OpenRouter or a compatible proxy).

| Model | `--model` (native id / OpenRouter id) | Context | Max output | Price in / out per 1M | AA Index |
|---|---|---|---|---|---|
| Claude Opus 5 (flagship) | `claude-opus-5` / `anthropic/claude-opus-5` | 1M | 128K | $5 / $25 | 61 (max) |
| Claude Sonnet 5 (balanced) | `claude-sonnet-5` / `anthropic/claude-sonnet-5` | 1M | 128K | $3 / $15 (intro $2/$10 until 2026-08-31) | 53 (max) |
| Claude Haiku 4.5 (budget) | `claude-haiku-4-5` / `anthropic/claude-haiku-4.5` | 200K | 64K | $1 / $5 | — |

**Base URL for `llm-fingerprint` (options):**
- OpenRouter: `https://openrouter.ai/api/v1`, key `OPENROUTER_API_KEY`, `--model anthropic/claude-opus-5`
- Your own compatible proxy to `api.anthropic.com` — at your discretion

---

## 3. Google — the Gemini 3.x Flash family

**Base URL:** `https://generativelanguage.googleapis.com/v1beta/openai` (native OpenAI-compatible Gemini API gateway)
**Key:** `GEMINI_API_KEY`

Google's entire frontier line right now is the Flash 3.x family. Three
price/intelligence tiers for substitution testing.

| Model | `--model` (API id) | Context | Max output | Price in / out per 1M | AA Index |
|---|---|---|---|---|---|
| Gemini 3.6 Flash (flagship, GA 2026-07-21) | `gemini-3.6-flash` | 1M | 65K | $1.50 / $7.50 | 50 |
| Gemini 3.5 Flash (stable frontier) | `gemini-3.5-flash` | 1M | 65K | per pricing docs | ~48 |
| Gemini 3.5 Flash-Lite (throughput/budget) | `gemini-3.5-flash-lite` | 1M | 65K | per pricing docs | — |

---

## 4. Ready-to-use `collect` commands

```bash
# OpenAI
export OPENAI_API_KEY=...
llm-fingerprint collect \
  --base-url https://api.openai.com/v1 \
  --api-key-env OPENAI_API_KEY \
  --model gpt-5.6-sol --out refs/gpt-5.6-sol.json

# Anthropic via OpenRouter
export OPENROUTER_API_KEY=...
llm-fingerprint collect \
  --base-url https://openrouter.ai/api/v1 \
  --api-key-env OPENROUTER_API_KEY \
  --model anthropic/claude-opus-5 --out refs/claude-opus-5.json

# Google Gemini (native OpenAI-compatible gateway)
export GEMINI_API_KEY=...
llm-fingerprint collect \
  --base-url https://generativelanguage.googleapis.com/v1beta/openai \
  --api-key-env GEMINI_API_KEY \
  --model gemini-3.6-flash --out refs/gemini-3.6-flash.json
```

After collecting references — verify the suspect provider:

```bash
llm-fingerprint verify \
  --base-url https://<suspect>/v1 \
  --api-key-env SUSPECT_KEY \
  --model gpt-5.6-sol \
  --reference refs/gpt-5.6-sol.json
```

> **Reasoning models.** All the frontier models above are reasoning models.
> For both collection and verification, `--reasoning on --max-tokens 128` is
> mandatory — otherwise `content` comes back empty (tokens go into hidden
> reasoning), the distribution is sparse, and the verdict is unreliable. For
> near-frontier open-weights models (GPT-OSS, Qwen3) larger `--max-tokens`
> (up to 512) may be needed, since they emit long reasoning before the final
> answer.

---

## 5. Sources (verified 2026-07-28)

- **OpenAI Models:** https://developers.openai.com/api/docs/models — `gpt-5.6-sol/terra/luna`, context, prices.
- **Anthropic Models Overview:** https://platform.claude.com/docs/en/docs/about-claude/models/overview — `claude-opus-5`, `claude-sonnet-5`, `claude-haiku-4-5`, prices.
- **Gemini API Pricing:** https://ai.google.dev/gemini-api/docs/pricing — Gemini 3.6 Flash $1.50/$7.50.
- **Gemini Models:** https://ai.google.dev/gemini-api/docs/models — `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`.
- **Artificial Analysis LLM Leaderboard:** https://artificialanalysis.ai/leaderboards/models — Intelligence Index (AA Index) per model.
- **Artificial Analysis — Four Frontier Launches in Eight Days:** https://artificialanalysis.ai/articles/four-frontier-launches-in-eight-days-six-labs-now-field-a-model-above-50-on-the-artificial-analysis-intelligence-index — six labs with an index > 50.
- **Mungomash — Frontier AI models:** https://mungomash.com/ai/models/ — release dates and prices.
