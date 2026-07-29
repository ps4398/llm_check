# LLM model reference: OpenAI / Anthropic / Google

**Languages:** English (current) · [Русская версия](./models-reference.ru.md)

A full catalog of the **text/chat LLMs** of the three main Western labs,
available through their public APIs as of the reconciliation date. The purpose
is to quickly find the correct `--model` identifier for `llm-fingerprint
collect` / `verify` and to understand which models are still in service and
which have been retired.

> **Reconciliation date:** 2026-07-28. Data is gathered from official primary
> sources (see [§5 Sources](#5-sources)), not from model memory. Model
> identifiers, statuses, and retirement dates change periodically — before
> productive use, cross-check against the provider's current documentation.

> **Relation to [`refs/frontier_models.md`](../refs/frontier_models.md).** That
> file is a curated nine-model frontier set (3 per lab) **with prices, context,
> and ready-to-use `collect`/`verify` commands**. This one is the **full
> catalog** of all chat LLMs without prices (prices go stale quickly and would
> be duplicated). Use `refs/frontier_models.md` for frontier testing; this
> document is for understanding the whole model lineup and picking a candidate
> to collect.

> **Scope.** Only text/chat LLMs, including reasoning and coding models
> (o-series, Codex), available via chat completions. Pure embeddings, TTS/STT,
> image-gen (DALL·E, GPT Image, Nano Banana), video (Sora, Veo), music (Lyria),
> moderation, and realtime-only models are **excluded** — they don't fit
> text-distribution fingerprinting.

> **Key safety.** The CLI accepts only the **name of an environment variable**
> (`--api-key-env`); the key value is never written to disk and never reaches
> the history DB. The tables below contain only model identifiers and
> endpoints.

**Unified column template across all tables:**

| Model | `--model` (API id) | Family | Status | Context | Purpose |
|---|---|---|---|---|---|

Statuses: **GA** — generally available; **Preview** — pre-release;
**Legacy** — deprecated but still responding on the API; **Retired** — removed,
requests are rejected.

---

## 1. OpenAI

**Base URL:** `https://api.openai.com/v1` (native OpenAI-compatible endpoint)
**Key:** `OPENAI_API_KEY`
**Docs:** https://developers.openai.com/api/docs/models/all

The current frontier is three tiers of the **5.6** generation (Sol/Terra/Luna),
then down through generations 5.5 → 5.0; a parallel branch of reasoning models,
the **o-series** (o1–o4), is gradually being replaced by GPT-5.x with
configurable reasoning effort.

### 1.1. Current models (GA / Preview)

| Model | `--model` (API id) | Family | Status | Context | Purpose |
|---|---|---|---|---|---|
| GPT-5.6 Sol | `gpt-5.6-sol` (alias `gpt-5.6`) | GPT-5.6 | GA | 1.05M | Flagship for complex professional work |
| GPT-5.6 Terra | `gpt-5.6-terra` | GPT-5.6 | GA | 1.05M | Balanced intelligence vs. cost |
| GPT-5.6 Luna | `gpt-5.6-luna` | GPT-5.6 | GA | 1.05M | Budget tier of the 5.6 generation |
| GPT-5.5 | `gpt-5.5` | GPT-5.5 | GA | — | Coding and professional work |
| GPT-5.5 Pro | `gpt-5.5-pro` | GPT-5.5 | GA | — | Smarter/more accurate than base 5.5 |
| GPT-5.4 | `gpt-5.4` | GPT-5.4 | GA | — | Affordable model for coding and work |
| GPT-5.4 Pro | `gpt-5.4-pro` | GPT-5.4 | GA | — | Smarter/more accurate than base 5.4 |
| GPT-5.4 mini | `gpt-5.4-mini` | GPT-5.4 | GA | — | Strong mini: coding, computer use, subagents |
| GPT-5.4 nano | `gpt-5.4-nano` | GPT-5.4 | GA | — | Cheapest 5.4 tier for high volume |
| GPT-5.3-Codex | `gpt-5.3-codex` | GPT-5.x | GA | — | Today's most capable agentic-coding model |
| GPT-5.2 | `gpt-5.2` | GPT-5.x | GA | — | Previous frontier, configurable reasoning |
| GPT-5.2 Pro | `gpt-5.2-pro` | GPT-5.x | GA | — | Previous Pro tier |
| GPT-5.1 | `gpt-5.1` | GPT-5.x | GA | — | Coding and agentic tasks, configurable reasoning |
| GPT-5 | `gpt-5` | GPT-5.x | GA | — | Previous reasoning model for coding/agents |
| GPT-5 mini | `gpt-5-mini` | GPT-5.x | GA | — | Near-frontier intelligence for cheap tasks |
| GPT-5 nano | `gpt-5-nano` | GPT-5.x | GA | — | Fastest/cheapest GPT-5 |
| GPT-5 Pro | `gpt-5-pro` | GPT-5.x | GA | — | Smarter/more accurate than base GPT-5 |
| o3 | `o3` | o-series | GA | — | Reasoning model for hard tasks (to succeed GPT-5) |
| o3-pro | `o3-pro` | o-series | GA | — | o3 with more compute |
| GPT-4.1 | `gpt-4.1` | GPT-4.1 | GA | — | Smartest non-reasoning model |
| GPT-4.1 mini | `gpt-4.1-mini` | GPT-4.1 | GA | — | Smaller/faster than 4.1 |
| GPT-4o mini | `gpt-4o-mini` | GPT-4o | GA | — | Fast, cheap small model |

> Context is given only for the 5.6 generation (1.05M — see
> `refs/frontier_models.md`); OpenAI doesn't publish a single number on the
> `models/all` index page for the rest — see each model's card.

### 1.2. Legacy / Retired (removed or being decommissioned)

| Model | `--model` (API id) | Family | Status | Purpose / note |
|---|---|---|---|---|
| GPT-5.3 Chat | `gpt-5.3-chat` | GPT-5.x | Legacy | Instant model in ChatGPT |
| GPT-5.2 Chat | `gpt-5.2-chat` | GPT-5.x | Legacy | Model in ChatGPT |
| GPT-5.2-Codex | `gpt-5.2-codex` | GPT-5.x | Legacy | Coding for long agentic tasks |
| GPT-5.1 Chat | `gpt-5.1-chat` | GPT-5.x | Legacy | Model in ChatGPT |
| GPT-5.1-Codex | `gpt-5.1-codex` | GPT-5.x | Legacy | Agentic coding in Codex |
| GPT-5.1-Codex-Max | `gpt-5.1-codex-max` | GPT-5.x | Legacy | Long tasks in Codex |
| GPT-5.1-Codex mini | `gpt-5.1-codex-mini` | GPT-5.x | Legacy | Cheap Codex |
| GPT-5 Chat | `gpt-5-chat` | GPT-5.x | Legacy | Model in ChatGPT |
| GPT-5-Codex | `gpt-5-codex` | GPT-5.x | Legacy | Agentic coding in Codex |
| codex-mini-latest | `codex-mini-latest` | GPT-5.x | Legacy | Fast-reasoning for the Codex CLI |
| o4-mini | `o4-mini` | o-series | Legacy | Retired; succeeded by GPT-5 mini |
| o4-mini-deep-research | `o4-mini-deep-research` | o-series | Legacy | Deep-research, cheaper |
| o3-deep-research | `o3-deep-research` | o-series | Legacy | Most powerful deep-research |
| o3-mini | `o3-mini` | o-series | Legacy | Small alternative to o3 |
| o1 | `o1` | o-series | Legacy | Previous full o-series |
| o1-mini | `o1-mini` | o-series | Legacy | Small alternative to o1 |
| o1-pro | `o1-pro` | o-series | Legacy | o1 with more compute |
| o1 Preview | `o1-preview` | o-series | Legacy | Preview of the first o-series |
| GPT-4.1 nano | `gpt-4.1-nano` | GPT-4.1 | Legacy | Cheapest 4.1 tier |
| GPT-4o | `gpt-4o` | GPT-4o | Legacy | General-purpose omni model (retire 2026-02-13) |
| ChatGPT-4o | `chatgpt-4o-latest` | GPT-4o | Legacy | 4o variant for ChatGPT |
| GPT-4o mini Search Preview | `gpt-4o-mini-search-preview` | GPT-4o | Legacy | Web-search, small |
| GPT-4o Search Preview | `gpt-4o-search-preview` | GPT-4o | Legacy | Web-search in Chat Completions |
| computer-use-preview | `computer-use-preview` | GPT-4o | Legacy | Special model for the computer-use tool |
| GPT-4 Turbo | `gpt-4-turbo` | GPT-4 | Legacy | Old high-intelligence model |
| GPT-4 Turbo Preview | `gpt-4-turbo-preview` | GPT-4 | Legacy | Old fast GPT-4 |
| GPT-4 | `gpt-4` | GPT-4 | Legacy | Old high-intelligence model |
| GPT-4.5 Preview | `gpt-4.5-preview` | GPT-4 | Legacy | Large preview model |
| GPT-3.5 Turbo | `gpt-3.5-turbo` | GPT-3.5 | Legacy | Legacy model for cheap chat |

> Per OpenAI's Model Release Notes, **GPT-4o, GPT-4.1, GPT-4.1 mini** and a
> number of other legacy models entered retirement (first wave 2026-02-13).
> Before full shutdown they may be listed as `Deprecated`; after — they return
> 404/410. Before collect/verify on such an id, make sure it still responds.

---

## 2. Anthropic

⚠️ **Important:** the native Anthropic endpoint (`api.anthropic.com`) is **not**
OpenAI-compatible. `llm-fingerprint` speaks the `/v1/chat/completions` protocol,
so use an **OpenAI-compatible gateway**:

- **OpenRouter:** `https://openrouter.ai/api/v1`, key `OPENROUTER_API_KEY`,
  `--model anthropic/<id>` (with the `anthropic/` prefix).
- Your own compatible proxy to `api.anthropic.com` — at your discretion.

**Docs:** https://platform.claude.com/docs/en/about-claude/models/overview

Three classic tiers — **Opus** (flagship) / **Sonnet** (balanced) / **Haiku**
(budget/speed). Since 2026 the **Fable** (5th-gen flagship) and **Mythos**
(defensive cybersecurity, by invitation) tiers have been added.

### 2.1. Current models (GA / Preview / invitation-only)

| Model | `--model` (native id / OpenRouter id) | Family | Status | Context | Purpose |
|---|---|---|---|---|---|
| Claude Fable 5 | `claude-fable-5` / `anthropic/claude-fable-5` | Fable | GA | 1M | 5th generation for long-lived agents |
| Claude Opus 5 | `claude-opus-5` / `anthropic/claude-opus-5` | Opus | GA | 1M | Complex agentic coding and enterprise |
| Claude Sonnet 5 | `claude-sonnet-5` / `anthropic/claude-sonnet-5` | Sonnet | GA | 1M | Best speed/intelligence balance |
| Claude Haiku 4.5 | `claude-haiku-4-5` / `anthropic/claude-haiku-4.5` | Haiku | GA | 200K | Fastest with near-frontier intelligence |
| Claude Mythos 5 | `claude-mythos-5` | Mythos | Invitation-only | 1M | Defensive cybersecurity (Project Glasswing) |
| Claude Mythos Preview | `claude-mythos-preview` | Mythos | Invitation-only | — | Defensive cybersecurity (Project Glasswing) |

> **Fable 5 — timeline.** Released 2026-06-09 → paused after ~72 h
> (2026-06-12) → relaunched 2026-07-01. When collecting references under
> `claude-fable-5`, keep in mind the model went through a downtime window in
> June.

### 2.2. Legacy / Deprecated

| Model | `--model` (native id / OpenRouter id) | Family | Status | Purpose / note |
|---|---|---|---|---|
| Claude Opus 4.8 | `claude-opus-4-8` / `anthropic/claude-opus-4-8` | Opus | Legacy | Moderate-latency Opus |
| Claude Opus 4.7 | `claude-opus-4-7` / `anthropic/claude-opus-4-7` | Opus | Legacy | New tokenizer |
| Claude Opus 4.6 | `claude-opus-4-6` / `anthropic/claude-opus-4-6` | Opus | Legacy | Extended thinking deprecated |
| Claude Opus 4.5 | `claude-opus-4-5` / `anthropic/claude-opus-4-5` | Opus | Legacy | Moderate-latency Opus |
| Claude Opus 4.1 | `claude-opus-4-1` / `anthropic/claude-opus-4-1` | Opus | Retire 2026-08-05 | Older Opus model |
| Claude Sonnet 4.6 | `claude-sonnet-4-6` / `anthropic/claude-sonnet-4-6` | Sonnet | Legacy | Extended thinking deprecated |
| Claude Sonnet 4.5 | `claude-sonnet-4-5` / `anthropic/claude-sonnet-4-5` | Sonnet | Legacy | Fast-tier Sonnet |

> Every model id is a **pinned snapshot**. Anthropic has no bare-word aliases
> like `opus`/`sonnet`/`haiku`; for 4.6+ dateless pinned ids are used, for
> older ones dated snapshots (a dateless alias points to a specific dated
> one). For `llm-fingerprint` this is valuable: the same id always yields the
> same behavior, with no hidden alias-rotation drift.

---

## 3. Google — Gemini

**Base URL:** `https://generativelanguage.googleapis.com/v1beta/openai`
(native OpenAI-compatible Gemini API gateway)
**Key:** `GEMINI_API_KEY`
**Docs:** https://ai.google.dev/gemini-api/docs/models

The current frontier is the Flash **3.x** family (GA 2026-07-21), plus a Pro
branch in preview and the stable **2.5** family. Tiers: **Pro** (max
intelligence), **Flash** (balanced), **Flash-Lite** (throughput/budget).

### 3.1. Current models (Stable / Preview)

| Model | `--model` (API id) | Family | Status | Purpose |
|---|---|---|---|---|
| Gemini 3.6 Flash | `gemini-3.6-flash` | Gemini 3.x Flash | Stable (GA 2026-07-21) | Balanced speed/intelligence, active tasks |
| Gemini 3.5 Flash | `gemini-3.5-flash` | Gemini 3.x Flash | Stable | Smartest for agents and coding |
| Gemini 3.5 Flash-Lite | `gemini-3.5-flash-lite` | Gemini 3.x Flash | Stable | Fastest/cheapest in the 3.5 family |
| Gemini 3.1 Flash-Lite | `gemini-3.1-flash-lite` | Gemini 3.x Flash | Stable | SOTA level at a very low price |
| Gemini 3.1 Pro | `gemini-3.1-pro-preview` | Gemini 3.x Pro | Preview | Advanced intelligence, hard tasks |
| Gemini 3 Flash | `gemini-3-flash-preview` | Gemini 3.x Flash | Preview | Cheap, on par with large models |
| Gemini 2.5 Pro | `gemini-2.5-pro` | Gemini 2.5 Pro | Stable | Most advanced for complex tasks |
| Gemini 2.5 Flash | `gemini-2.5-flash` | Gemini 2.5 Flash | Stable | Price/performance for high volume |
| Gemini 2.5 Flash-Lite | `gemini-2.5-flash-lite` | Gemini 2.5 Flash | Stable | Fastest/cheapest multimodal 2.5 |

> All current Gemini Flash/Pro models have a **1M-token** context window and a
> ~65K max output (for the 3.x generation). Verify exact figures on the run
> date against the model card.

### 3.2. Deprecated / Retired

| Model | `--model` (API id) | Family | Status | Purpose / note |
|---|---|---|---|---|
| Gemini 3 Pro Preview | `gemini-3-pro-preview` | Gemini 3 Pro | Shut down | Former SOTA reasoning model |
| Gemini 3.1 Flash-Lite Preview | `gemini-3.1-flash-lite-preview` | Gemini 3.x Flash | Shut down | Preview, superseded by the stable version |
| Gemini 2.0 Flash | `gemini-2.0-flash` | Gemini 2.0 | Retired (2026-06-01) | 1M context, native tools |
| Gemini 2.0 Flash-Lite | `gemini-2.0-flash-lite` | Gemini 2.0 | Retired (2026-06-01) | Price/latency optimization |

> Per the Gemini API release notes, the stable **2.0 Flash** and **2.0
> Flash-Lite** were shut down 2026-06-01; the Stable Live API 2.0 was not
> affected. Avoid collecting references under retired versions — their behavior
> can no longer be re-measured.

---

## 4. Relation to the `llm-fingerprint` tool

The value from the **`--model`** column goes straight into the CLI unchanged:

```bash
# OpenAI (native endpoint)
llm-fingerprint collect --base-url https://api.openai.com/v1 \
  --api-key-env OPENAI_API_KEY --model gpt-5.6-sol --out refs/gpt-5.6-sol.json

# Anthropic via OpenRouter (needs the anthropic/ prefix)
llm-fingerprint collect --base-url https://openrouter.ai/api/v1 \
  --api-key-env OPENROUTER_API_KEY \
  --model anthropic/claude-opus-5 --out refs/claude-opus-5.json

# Google Gemini (native OpenAI-compatible gateway)
llm-fingerprint collect \
  --base-url https://generativelanguage.googleapis.com/v1beta/openai \
  --api-key-env GEMINI_API_KEY --model gemini-3.6-flash \
  --out refs/gemini-3.6-flash.json
```

**Full flag reference and the JSON contract** — in
[`docs/cli-reference.md`](./cli-reference.md).
**The step-by-step provider-testing guide** — in
[`PROVIDER_TESTING_GUIDE.md`](../PROVIDER_TESTING_GUIDE.md) and
[`SKILL.md`](../SKILL.md).
**Prices, context, and ready-to-use commands for the frontier nine** — in
[`refs/frontier_models.md`](../refs/frontier_models.md).

### Aggregators and id substitution

Aggregators (Venice, OpenRouter, and others) proxy these models under their
**own ids**, often with different naming rules:

- **OpenRouter:** a vendor prefix — `anthropic/claude-opus-5`,
  `openai/gpt-5.6-sol`, `google/gemini-3.6-flash`. The native id is in the body.
- **Venice.ai:** a hyphenated format — `openai-gpt-56-sol` (dots → hyphens),
  `claude-opus-5`, `gemini-3-6-flash`. The full Venice catalog is available via
  `GET /models`.
- When collecting a reference from an aggregator, make sure the hidden wrapper
  (system prompt) is disabled via `--extra-body`, otherwise the fingerprint is
  distorted by middleware rather than by the model itself.

> **The tool's main goal** is to catch exactly this kind of substitution: a
> provider advertises `gpt-5.6-sol` but runs `gpt-5.6-luna` or a
> quantized/cached version under the hood. Collect a reference at the lab's
> "honest" endpoint, then `verify` the suspect provider against that reference
> — a JSD > 0.35 means MISMATCH.

---

## 5. Sources

All data was reconciled 2026-07-28 against the labs' official primary sources:

- **OpenAI — All Models:** https://developers.openai.com/api/docs/models/all —
  full catalog with identifiers and statuses (GA / Deprecated).
- **OpenAI — Model Release Notes:** https://help.openai.com/en/articles/9624314-model-release-notes —
  the retirement schedule (incl. GPT-4o / 4.1 / 4.1 mini, 2026-02-13).
- **Anthropic — Models Overview:** https://platform.claude.com/docs/en/about-claude/models/overview —
  current and legacy Claude models, context, pinned-snapshot id semantics.
- **Anthropic — Model Deprecations:** https://platform.claude.com/docs/en/about-claude/model-deprecations —
  retirement dates (incl. Claude Opus 4.1, 2026-08-05).
- **Anthropic — Redeploying Fable 5:** https://www.anthropic.com/news/redeploying-fable-5 —
  confirmation of Claude Fable 5 status (GA since 2026-07-01).
- **Google — Gemini API Models:** https://ai.google.dev/gemini-api/docs/models —
  the current Gemini lineup with identifiers and statuses.
- **Google — Gemini API Models (detail):** https://ai.google.dev/gemini-api/docs/models/gemini —
  exact API ids for Pro/Flash/Flash-Lite per generation.
- **Google — Gemini API Release notes:** https://ai.google.dev/gemini-api/docs/changelog —
  GA and shutdown dates (Gemini 3.6/3.5 Flash GA 2026-07-21; 2.0 Flash retire 2026-06-01).
