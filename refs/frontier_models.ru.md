# Frontier Models для тестирования (`llm-fingerprint`)

Эталонный пул актуальных фронтир-моделей для сбора (`collect`) и верификации (`verify`).
Охват — по **3 модели** от каждой из трёх главных западных лабораторий (OpenAI, Anthropic, Google).

**Языки:** [English version](./frontier_models.md) · Русская версия (текущая)

> **Дата сводки:** 2026-07-28. Данные собраны из первоисточников (см. раздел «Источники»), а не из памяти модели. Цены и идентификаторы моделей периодически меняются — перед продуктивным использованием сверяйтесь с актуальной документацией провайдера.

> **Безопасность ключей:** CLI принимает только **имя переменной окружения** (`--api-key-env`), значение ключа никогда не пишется на диск и не попадает в history DB. В таблице ниже — только идентификаторы моделей и эндпоинты.

---

## 1. OpenAI — семейство GPT-5.6

**Base URL:** `https://api.openai.com/v1` (нативный OpenAI-совместимый endpoint)
**Ключ:** `OPENAI_API_KEY`

Весь текущий фронтирный ряд OpenAI — три тира одного поколения 5.6. Это удобная тройка для проверки подмены «дешёвый тир под видом флагмана» (Sol ↔ Terra ↔ Luna).

| Модель | `--model` (API id) | Контекст | Макс. вывод | Цена in / out за 1M | AA Index |
|---|---|---|---|---|---|
| GPT-5.6 Sol (флагман) | `gpt-5.6-sol` (alias `gpt-5.6`) | 1.05M | 128K | $5 / $30 | 59 (max) |
| GPT-5.6 Terra (баланс) | `gpt-5.6-terra` | 1.05M | 128K | $2.50 / $15 | 55 (max) |
| GPT-5.6 Luna (бюджет) | `gpt-5.6-luna` | 1.05M | 128K | $1 / $6 | 51 (max) |

---

## 2. Anthropic — семейство Claude 5 / Haiku 4.5

⚠️ **Важно:** нативный Anthropic endpoint **не** является OpenAI-совместимым. `llm-fingerprint` говорит на протоколе `/v1/chat/completions`, поэтому для Anthropic используйте **OpenAI-совместимый шлюз** (OpenRouter или совместимый прокси).

| Модель | `--model` (нативный id / OpenRouter id) | Контекст | Макс. вывод | Цена in / out за 1M | AA Index |
|---|---|---|---|---|---|
| Claude Opus 5 (флагман) | `claude-opus-5` / `anthropic/claude-opus-5` | 1M | 128K | $5 / $25 | 61 (max) |
| Claude Sonnet 5 (баланс) | `claude-sonnet-5` / `anthropic/claude-sonnet-5` | 1M | 128K | $3 / $15 (интро $2/$10 до 31.08.2026) | 53 (max) |
| Claude Haiku 4.5 (бюджет) | `claude-haiku-4-5` / `anthropic/claude-haiku-4.5` | 200K | 64K | $1 / $5 | — |

**Base URL для `llm-fingerprint` (варианты):**
- OpenRouter: `https://openrouter.ai/api/v1`, ключ `OPENROUTER_API_KEY`, `--model anthropic/claude-opus-5`
- Собственный совместимый прокси к `api.anthropic.com` — на ваше усмотрение

---

## 3. Google — семейство Gemini 3.x Flash

**Base URL:** `https://generativelanguage.googleapis.com/v1beta/openai` (нативный OpenAI-совместимый шлюз Gemini API)
**Ключ:** `GEMINI_API_KEY`

Вся фронтирная линейка Google сейчас — Flash-семейство 3.x. Три уровня цены/интеллекта для проверки подмены.

| Модель | `--model` (API id) | Контекст | Макс. вывод | Цена in / out за 1M | AA Index |
|---|---|---|---|---|---|
| Gemini 3.6 Flash (флагман, GA 21.07.2026) | `gemini-3.6-flash` | 1M | 65K | $1.50 / $7.50 | 50 |
| Gemini 3.5 Flash (стабильный фронтир) | `gemini-3.5-flash` | 1M | 65K | по докам pricing | ~48 |
| Gemini 3.5 Flash-Lite (throughput/бюджет) | `gemini-3.5-flash-lite` | 1M | 65K | по докам pricing | — |

---

## 4. Готовые команды `collect`

```bash
# OpenAI
export OPENAI_API_KEY=...
llm-fingerprint collect \
  --base-url https://api.openai.com/v1 \
  --api-key-env OPENAI_API_KEY \
  --model gpt-5.6-sol --out refs/gpt-5.6-sol.json

# Anthropic через OpenRouter
export OPENROUTER_API_KEY=...
llm-fingerprint collect \
  --base-url https://openrouter.ai/api/v1 \
  --api-key-env OPENROUTER_API_KEY \
  --model anthropic/claude-opus-5 --out refs/claude-opus-5.json

# Google Gemini (нативный OpenAI-совместимый шлюз)
export GEMINI_API_KEY=...
llm-fingerprint collect \
  --base-url https://generativelanguage.googleapis.com/v1beta/openai \
  --api-key-env GEMINI_API_KEY \
  --model gemini-3.6-flash --out refs/gemini-3.6-flash.json
```

После сбора эталонов — верификация подозрительного провайдера:

```bash
llm-fingerprint verify \
  --base-url https://<suspect>/v1 \
  --api-key-env SUSPECT_KEY \
  --model gpt-5.6-sol \
  --reference refs/gpt-5.6-sol.json
```

> **Reasoning-модели.** Все frontier-модели выше — reasoning. При сборе и
> верификации обязательно `--reasoning on --max-tokens 128`, иначе `content`
> приходит пустым (токены уходят в скрытый reasoning), а распределение
> получается разреженным и вердикт — недостоверным. Для near-frontier
> open-weights моделей (GPT-OSS, Qwen3) могут потребоваться большие
> `--max-tokens` (до 512), т.к. они пишут длинный reasoning перед финальным
> ответом.

---

## 5. Источники (сверены 2026-07-28)

- **OpenAI Models:** https://developers.openai.com/api/docs/models — `gpt-5.6-sol/terra/luna`, контекст, цены.
- **Anthropic Models Overview:** https://platform.claude.com/docs/en/docs/about-claude/models/overview — `claude-opus-5`, `claude-sonnet-5`, `claude-haiku-4-5`, цены.
- **Gemini API Pricing:** https://ai.google.dev/gemini-api/docs/pricing — Gemini 3.6 Flash $1.50/$7.50.
- **Gemini Models:** https://ai.google.dev/gemini-api/docs/models — `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`.
- **Artificial Analysis LLM Leaderboard:** https://artificialanalysis.ai/leaderboards/models — Intelligence Index (AA Index) по моделям.
- **Artificial Analysis — Four Frontier Launches in Eight Days:** https://artificialanalysis.ai/articles/four-frontier-launches-in-eight-days-six-labs-now-field-a-model-above-50-on-the-artificial-analysis-intelligence-index — шесть лаб с индексом > 50.
- **Mungomash — Frontier AI models:** https://mungomash.com/ai/models/ — даты релизов и цены.
