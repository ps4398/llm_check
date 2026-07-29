# Справочник моделей LLM: OpenAI / Anthropic / Google

**Языки:** [English version](./models-reference.md) · Русская версия (текущая)

Полный каталог **текстовых/чатовых LLM** трёх главных западных лабораторий,
доступных через их публичные API по состоянию на дату сверки. Назначение —
быстро найти правильный идентификатор `--model` для `llm-fingerprint collect`
/ `verify` и понять, какие модели ещё в строю, а какие уже сняты.

> **Дата сверки:** 2026-07-28. Данные собраны из официальных первоисточников
> (см. [§5 Источники](#5-источники)), а не из памяти модели. Идентификаторы
> моделей, статусы и даты вывода из эксплуатации периодически меняются —
> перед продуктивным использованием сверяйтесь с актуальной документацией
> провайдера.

> **Связь с [`refs/frontier_models.md`](../refs/frontier_models.md).** Там —
> кураторская девятка фронтирных моделей (по 3 на лаб) **с ценами, контекстом
> и готовыми командами `collect`/`verify`**. Здесь — **полный каталог** всех
> чат-LLМ без цен (цены быстро устаревают и дублировались бы). Для
> фронтирного тестирования используйте `refs/frontier_models.md`; этот документ
> — для понимания всего модельного ряда и подбора кандидата на collect.

> **Охват.** Только текстовые/чатовые LLM, включая reasoning- и
> coding-модели (o-series, Codex), доступные через chat completions. Чистые
> embeddings, TTS/STT, image-gen (DALL·E, GPT Image, Nano Banana), video
> (Sora, Veo), music (Lyria), moderation и realtime-only-модели сюда **не
> входят** — они не подходят для fingerprinting текстовых распределений.

> **Безопасность ключей.** CLI принимает только **имя переменной окружения**
> (`--api-key-env`); значение ключа никогда не пишется на диск и не попадает в
> history DB. В таблицах ниже — только идентификаторы моделей и эндпоинты.

**Единый шаблон колонок во всех таблицах:**

| Модель | `--model` (API id) | Семейство | Статус | Контекст | Назначение |
|---|---|---|---|---|---|

Статусы: **GA** — общедоступна; **Preview** — предварительная версия;
**Legacy** — устаревшая, но ещё отвечающая на API; **Retired** — снята,
запросы отвергаются.

---

## 1. OpenAI

**Base URL:** `https://api.openai.com/v1` (нативный OpenAI-совместимый endpoint)
**Ключ:** `OPENAI_API_KEY`
**Документация:** https://developers.openai.com/api/docs/models/all

Текущий фронтир — три тира поколения **5.6** (Sol/Terra/Luna), далее вниз по
поколениям 5.5 → 5.0; параллельная ветвь reasoning-моделей **o-series**
(o1–o4), которую постепенно сменяют GPT-5.x с configurable reasoning effort.

### 1.1. Актуальные модели (GA / Preview)

| Модель | `--model` (API id) | Семейство | Статус | Контекст | Назначение |
|---|---|---|---|---|---|
| GPT-5.6 Sol | `gpt-5.6-sol` (alias `gpt-5.6`) | GPT-5.6 | GA | 1.05M | Флагман для сложной профессиональной работы |
| GPT-5.6 Terra | `gpt-5.6-terra` | GPT-5.6 | GA | 1.05M | Баланс интеллекта и стоимости |
| GPT-5.6 Luna | `gpt-5.6-luna` | GPT-5.6 | GA | 1.05M | Бюджетный тир поколения 5.6 |
| GPT-5.5 | `gpt-5.5` | GPT-5.5 | GA | — | Кодинг и профессиональная работа |
| GPT-5.5 Pro | `gpt-5.5-pro` | GPT-5.5 | GA | — | Умнее/точнее, чем базовый 5.5 |
| GPT-5.4 | `gpt-5.4` | GPT-5.4 | GA | — | Доступная модель для кодинга и работы |
| GPT-5.4 Pro | `gpt-5.4-pro` | GPT-5.4 | GA | — | Умнее/точнее базового 5.4 |
| GPT-5.4 mini | `gpt-5.4-mini` | GPT-5.4 | GA | — | Сильная mini: кодинг, computer use, сабагенты |
| GPT-5.4 nano | `gpt-5.4-nano` | GPT-5.4 | GA | — | Самый дешёвый тир 5.4 для больших объёмов |
| GPT-5.3-Codex | `gpt-5.3-codex` | GPT-5.x | GA | — | Самый способный agentic-coding модели на сегодня |
| GPT-5.2 | `gpt-5.2` | GPT-5.x | GA | — | Предыдущий фронтир, configurable reasoning |
| GPT-5.2 Pro | `gpt-5.2-pro` | GPT-5.x | GA | — | Предыдущий Pro-тир |
| GPT-5.1 | `gpt-5.1` | GPT-5.x | GA | — | Кодинг и агентные задачи, configurable reasoning |
| GPT-5 | `gpt-5` | GPT-5.x | GA | — | Предыдущая reasoning-модель для кодинга/агентов |
| GPT-5 mini | `gpt-5-mini` | GPT-5.x | GA | — | Околофронтирный интеллект для дешёвых задач |
| GPT-5 nano | `gpt-5-nano` | GPT-5.x | GA | — | Самый быстрый/дешёвый GPT-5 |
| GPT-5 Pro | `gpt-5-pro` | GPT-5.x | GA | — | Умнее/точнее базового GPT-5 |
| o3 | `o3` | o-series | GA | — | Reasoning-модель для сложных задач (сменит GPT-5) |
| o3-pro | `o3-pro` | o-series | GA | — | o3 с большим объёмом вычислений |
| GPT-4.1 | `gpt-4.1` | GPT-4.1 | GA | — | Самая умная не-reasoning модель |
| GPT-4.1 mini | `gpt-4.1-mini` | GPT-4.1 | GA | — | Меньше/быстрее, чем 4.1 |
| GPT-4o mini | `gpt-4o-mini` | GPT-4o | GA | — | Быстрая дешёвая small-модель |

> Контекст указан только для поколений 5.6 (1.05M — данные
> `refs/frontier_models.md`); для остальных OpenAI не публикует единое число
> на индексной странице `models/all` — см. карточку конкретной модели.

### 1.2. Legacy / Retired (сняты или выводятся из эксплуатации)

| Модель | `--model` (API id) | Семейство | Статус | Назначение / примечание |
|---|---|---|---|---|
| GPT-5.3 Chat | `gpt-5.3-chat` | GPT-5.x | Legacy | Instant-модель в ChatGPT |
| GPT-5.2 Chat | `gpt-5.2-chat` | GPT-5.x | Legacy | Модель в ChatGPT |
| GPT-5.2-Codex | `gpt-5.2-codex` | GPT-5.x | Legacy | Coding для долгих агентных задач |
| GPT-5.1 Chat | `gpt-5.1-chat` | GPT-5.x | Legacy | Модель в ChatGPT |
| GPT-5.1-Codex | `gpt-5.1-codex` | GPT-5.x | Legacy | Agentic-coding в Codex |
| GPT-5.1-Codex-Max | `gpt-5.1-codex-max` | GPT-5.x | Legacy | Долгие задачи в Codex |
| GPT-5.1-Codex mini | `gpt-5.1-codex-mini` | GPT-5.x | Legacy | Дешёвый Codex |
| GPT-5 Chat | `gpt-5-chat` | GPT-5.x | Legacy | Модель в ChatGPT |
| GPT-5-Codex | `gpt-5-codex` | GPT-5.x | Legacy | Agentic-coding в Codex |
| codex-mini-latest | `codex-mini-latest` | GPT-5.x | Legacy | Fast-reasoning для Codex CLI |
| o4-mini | `o4-mini` | o-series | Legacy | Снят; сменил GPT-5 mini |
| o4-mini-deep-research | `o4-mini-deep-research` | o-series | Legacy | Deep-research, более дешёвый |
| o3-deep-research | `o3-deep-research` | o-series | Legacy | Самый мощный deep-research |
| o3-mini | `o3-mini` | o-series | Legacy | Малая альтернатива o3 |
| o1 | `o1` | o-series | Legacy | Предыдущий полный o-series |
| o1-mini | `o1-mini` | o-series | Legacy | Малая альтернатива o1 |
| o1-pro | `o1-pro` | o-series | Legacy | o1 с большим объёмом вычислений |
| o1 Preview | `o1-preview` | o-series | Legacy | Превью первой o-series |
| GPT-4.1 nano | `gpt-4.1-nano` | GPT-4.1 | Legacy | Самый дешёвый тир 4.1 |
| GPT-4o | `gpt-4o` | GPT-4o | Legacy | Универсальная omni-модель (retire 13.02.2026) |
| ChatGPT-4o | `chatgpt-4o-latest` | GPT-4o | Legacy | Вариант 4o для ChatGPT |
| GPT-4o mini Search Preview | `gpt-4o-mini-search-preview` | GPT-4o | Legacy | Web-search, small |
| GPT-4o Search Preview | `gpt-4o-search-preview` | GPT-4o | Legacy | Web-search в Chat Completions |
| computer-use-preview | `computer-use-preview` | GPT-4o | Legacy | Спецмодель для computer-use tool |
| GPT-4 Turbo | `gpt-4-turbo` | GPT-4 | Legacy | Старая high-intelligence модель |
| GPT-4 Turbo Preview | `gpt-4-turbo-preview` | GPT-4 | Legacy | Старая быстрая GPT-4 |
| GPT-4 | `gpt-4` | GPT-4 | Legacy | Старая high-intelligence модель |
| GPT-4.5 Preview | `gpt-4.5-preview` | GPT-4 | Legacy | Большая preview-модель |
| GPT-3.5 Turbo | `gpt-3.5-turbo` | GPT-3.5 | Legacy | Legacy-модель для дешёвого чата |

> Согласно Model Release Notes OpenAI, **GPT-4o, GPT-4.1, GPT-4.1 mini** и ряд
> других legacy-моделей ушли в retirement (первая волна — 13.02.2026). До
> полного отключения они могут числиться как `Deprecated`, после — отвечают
> 404/410. Перед collect/verify на такой ID убедитесь, что он ещё отвечает.

---

## 2. Anthropic

⚠️ **Важно:** нативный Anthropic endpoint (`api.anthropic.com`) **не** является
OpenAI-совместимым. `llm-fingerprint` говорит на протоколе
`/v1/chat/completions`, поэтому используйте **OpenAI-совместимый шлюз**:

- **OpenRouter:** `https://openrouter.ai/api/v1`, ключ `OPENROUTER_API_KEY`,
  `--model anthropic/<id>` (с префиксом `anthropic/`).
- Собственный совместимый прокси к `api.anthropic.com` — на ваше усмотрение.

**Документация:** https://platform.claude.com/docs/en/about-claude/models/overview

Три классических тира — **Opus** (флагман) / **Sonnet** (баланс) / **Haiku**
(бюджет/скорость). С 2026 года добавлены тиры **Fable** (флагманское
5-е поколение) и **Mythos** (defensive-cybersecurity, по приглашению).

### 2.1. Актуальные модели (GA / Preview / invitation-only)

| Модель | `--model` (нативный id / OpenRouter id) | Семейство | Статус | Контекст | Назначение |
|---|---|---|---|---|---|
| Claude Fable 5 | `claude-fable-5` / `anthropic/claude-fable-5` | Fable | GA | 1M | 5-е поколение для долгоживущих агентов |
| Claude Opus 5 | `claude-opus-5` / `anthropic/claude-opus-5` | Opus | GA | 1M | Сложный agentic-кодинг и enterprise |
| Claude Sonnet 5 | `claude-sonnet-5` / `anthropic/claude-sonnet-5` | Sonnet | GA | 1M | Лучший баланс скорости и интеллекта |
| Claude Haiku 4.5 | `claude-haiku-4-5` / `anthropic/claude-haiku-4.5` | Haiku | GA | 200K | Самая быстрая с околофронтирным интеллектом |
| Claude Mythos 5 | `claude-mythos-5` | Mythos | Invitation-only | 1M | Defensive cybersecurity (Project Glasswing) |
| Claude Mythos Preview | `claude-mythos-preview` | Mythos | Invitation-only | — | Defensive cybersecurity (Project Glasswing) |

> **Fable 5 — хронология.** Релиз 09.06.2026 → приостановка через ~72 ч
> (12.06.2026) → повторный запуск 01.07.2026. При сборе референсов под
> `claude-fable-5` имейте в виду, что модель пережила downtime-окно в июне.

### 2.2. Legacy / Deprecated

| Модель | `--model` (нативный id / OpenRouter id) | Семейство | Статус | Назначение / примечание |
|---|---|---|---|---|
| Claude Opus 4.8 | `claude-opus-4-8` / `anthropic/claude-opus-4-8` | Opus | Legacy | Moderate-latency Opus |
| Claude Opus 4.7 | `claude-opus-4-7` / `anthropic/claude-opus-4-7` | Opus | Legacy | Новый токенизатор |
| Claude Opus 4.6 | `claude-opus-4-6` / `anthropic/claude-opus-4-6` | Opus | Legacy | Extended thinking deprecated |
| Claude Opus 4.5 | `claude-opus-4-5` / `anthropic/claude-opus-4-5` | Opus | Legacy | Moderate-latency Opus |
| Claude Opus 4.1 | `claude-opus-4-1` / `anthropic/claude-opus-4-1` | Opus | Retire 05.08.2026 | Старая Opus-модель |
| Claude Sonnet 4.6 | `claude-sonnet-4-6` / `anthropic/claude-sonnet-4-6` | Sonnet | Legacy | Extended thinking deprecated |
| Claude Sonnet 4.5 | `claude-sonnet-4-5` / `anthropic/claude-sonnet-4-5` | Sonnet | Legacy | Fast-tier Sonnet |

> Каждый model ID — **pinned snapshot**. У Anthropic нет bare-word алиасов
> вроде `opus`/`sonnet`/`haiku`; для 4.6+ используются dateless pinned ID,
> для более старых — dated-снапшоты (алиас без даты указывает на конкретный
> dated). Для `llm-fingerprint` это ценно: один и тот же ID всегда даёт
> одно и то же поведение, без скрытого drift'а от alias-ротации.

---

## 3. Google — Gemini

**Base URL:** `https://generativelanguage.googleapis.com/v1beta/openai`
(нативный OpenAI-совместимый шлюз Gemini API)
**Ключ:** `GEMINI_API_KEY`
**Документация:** https://ai.google.dev/gemini-api/docs/models

Текущий фронтир — Flash-семейство **3.x** (GA 21.07.2026), плюс Pro-ветвь в
preview и стабильное семейство **2.5**. Тиры: **Pro** (максимум интеллекта),
**Flash** (баланс), **Flash-Lite** (throughput/бюджет).

### 3.1. Актуальные модели (Stable / Preview)

| Модель | `--model` (API id) | Семейство | Статус | Назначение |
|---|---|---|---|---|
| Gemini 3.6 Flash | `gemini-3.6-flash` | Gemini 3.x Flash | Stable (GA 21.07.2026) | Баланс скорости и интеллекта, активные задачи |
| Gemini 3.5 Flash | `gemini-3.5-flash` | Gemini 3.x Flash | Stable | Самая умная для агентов и кодинга |
| Gemini 3.5 Flash-Lite | `gemini-3.5-flash-lite` | Gemini 3.x Flash | Stable | Самая быстрая/дешёвая в семействе 3.5 |
| Gemini 3.1 Flash-Lite | `gemini-3.1-flash-lite` | Gemini 3.x Flash | Stable | SOTA-уровень при очень низкой цене |
| Gemini 3.1 Pro | `gemini-3.1-pro-preview` | Gemini 3.x Pro | Preview | Продвинутый интеллект, сложные задачи |
| Gemini 3 Flash | `gemini-3-flash-preview` | Gemini 3.x Flash | Preview | Дешёвая, на уровне крупных моделей |
| Gemini 2.5 Pro | `gemini-2.5-pro` | Gemini 2.5 Pro | Stable | Самая продвинутая для сложных задач |
| Gemini 2.5 Flash | `gemini-2.5-flash` | Gemini 2.5 Flash | Stable | Цена/производительность для больших объёмов |
| Gemini 2.5 Flash-Lite | `gemini-2.5-flash-lite` | Gemini 2.5 Flash | Stable | Самая быстрая/дешёвая мультимодальная 2.5 |

> Все актуальные Gemini Flash/Pro имеют окно контекста **1M токенов** и
> максимальный вывод ~65K (для поколения 3.x). Точные цифры на дату
> прогона сверяйте в карточке модели.

### 3.2. Deprecated / Retired

| Модель | `--model` (API id) | Семейство | Статус | Назначение / примечание |
|---|---|---|---|---|
| Gemini 3 Pro Preview | `gemini-3-pro-preview` | Gemini 3 Pro | Shut down | Бывшая SOTA reasoning-модель |
| Gemini 3.1 Flash-Lite Preview | `gemini-3.1-flash-lite-preview` | Gemini 3.x Flash | Shut down | Preview, сменена stable-версией |
| Gemini 2.0 Flash | `gemini-2.0-flash` | Gemini 2.0 | Retired (01.06.2026) | Контекст 1M, нативные инструменты |
| Gemini 2.0 Flash-Lite | `gemini-2.0-flash-lite` | Gemini 2.0 | Retired (01.06.2026) | Оптимизация цена/задержка |

> Согласно release notes Gemini API, стабильные Gemini **2.0 Flash** и **2.0
> Flash-Lite** были отключены 01.06.2026; Stable Live API 2.0 это не затронуло.
> Старайтесь не собирать референсы под снятые версии — их поведение больше
> нельзя повторно измерить.

---

## 4. Связь с инструментом `llm-fingerprint`

Значение из колонки **`--model`** подставляется напрямую в CLI без изменений:

```bash
# OpenAI (нативный endpoint)
llm-fingerprint collect --base-url https://api.openai.com/v1 \
  --api-key-env OPENAI_API_KEY --model gpt-5.6-sol --out refs/gpt-5.6-sol.json

# Anthropic через OpenRouter (нужен префикс anthropic/)
llm-fingerprint collect --base-url https://openrouter.ai/api/v1 \
  --api-key-env OPENROUTER_API_KEY \
  --model anthropic/claude-opus-5 --out refs/claude-opus-5.json

# Google Gemini (нативный OpenAI-совместимый шлюз)
llm-fingerprint collect \
  --base-url https://generativelanguage.googleapis.com/v1beta/openai \
  --api-key-env GEMINI_API_KEY --model gemini-3.6-flash \
  --out refs/gemini-3.6-flash.json
```

**Полное описание флагов и JSON-контракт** — в [`docs/cli-reference.md`](./cli-reference.md).
**Пошаговый гайд тестирования нового провайдера** — в
[`PROVIDER_TESTING_GUIDE.md`](../PROVIDER_TESTING_GUIDE.md) и
[`SKILL.md`](../SKILL.md).
**Цены, контекст и готовые команды для фронтирной девятки** — в
[`refs/frontier_models.md`](../refs/frontier_models.md).

### Агрегаторы и подмена ID

Агрегаторы (Venice, OpenRouter и др.) проксируют эти модели под **собственными
ID**, часто с другими правилами именования:

- **OpenRouter:** префикс поставщика — `anthropic/claude-opus-5`,
  `openai/gpt-5.6-sol`, `google/gemini-3.6-flash`. Нативный ID — в теле.
- **Venice.ai:** hyphenated-формат — `openai-gpt-56-sol` (точки → дефисы),
  `claude-opus-5`, `gemini-3-6-flash`. Полный каталог Venice доступен через
  `GET /models`.
- При сборе референса с агрегатора сверьте, что скрытая обёртка (system prompt)
  отключена через `--extra-body`, иначе fingerprint будет искажён middleware,
  а не самой моделью.

> **Главная цель инструмента** — поймать именно такую подмену: провайдер
> заявляет `gpt-5.6-sol`, а под капотом крутит `gpt-5.6-luna` или
> квантизированную/кэшированную версию. Соберите референс на «честном»
> эндпоинте лаборатории, затем `verify` подозрительного провайдера против
> этого референса — JSD > 0.35 = MISMATCH.

---

## 5. Источники

Все данные сверены 2026-07-28 с официальными первоисточниками лабораторий:

- **OpenAI — All Models:** https://developers.openai.com/api/docs/models/all —
  полный каталог с идентификаторами и статусами (GA / Deprecated).
- **OpenAI — Model Release Notes:** https://help.openai.com/en/articles/9624314-model-release-notes —
  расписание retirement (в т.ч. GPT-4o / 4.1 / 4.1 mini, 13.02.2026).
- **Anthropic — Models Overview:** https://platform.claude.com/docs/en/about-claude/models/overview —
  текущие и legacy-модели Claude, контекст, pinned-snapshot-семантика ID.
- **Anthropic — Model Deprecations:** https://platform.claude.com/docs/en/about-claude/model-deprecations —
  даты вывода (в т.ч. Claude Opus 4.1, 05.08.2026).
- **Anthropic — Redeploying Fable 5:** https://www.anthropic.com/news/redeploying-fable-5 —
  подтверждение статуса Claude Fable 5 (GA с 01.07.2026).
- **Google — Gemini API Models:** https://ai.google.dev/gemini-api/docs/models —
  актуальный ряд Gemini с идентификаторами и статусами.
- **Google — Gemini API Models (detail):** https://ai.google.dev/gemini-api/docs/models/gemini —
  точные API-ID для Pro/Flash/Flash-Lite по поколениям.
- **Google — Gemini API Release notes:** https://ai.google.dev/gemini-api/docs/changelog —
  даты GA и отключений (Gemini 3.6/3.5 Flash GA 21.07.2026; 2.0 Flash retire 01.06.2026).
