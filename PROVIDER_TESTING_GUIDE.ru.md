# Гайд: тестирование нового LLM-провайдера

**Подробная методология чёрно-ящичной верификации — от discovery до verdict.**

**Языки:** [English version](./PROVIDER_TESTING_GUIDE.md) · Русская версия (текущая)

Для оператора или AI-агента, который впервые проверяет подозрительного
провайдера (реселлера, агрегатора, «теневой» API) и хочет получить
обоснованный, воспроизводимый результат.

> **Доверенный baseline этого проекта — Venice.ai.** Venice проксирует
> проприетарные frontier-модели трёх лабораторий (OpenAI GPT-5.6, Anthropic
> Claude, Google Gemini), и мы условно доверяем ему как опорному источнику
> эталонов: это относительно крупный публичный сервис, который дорожит
> репутацией и потому не заинтересован в подмене/квантизации/кэшировании
> моделей за спиной пользователя. Собранные с Venice эталоны валидированы
> (self-verify) и могут использоваться как ground truth для проверки **любого
> другого** провайдера, заявляющего те же модели. Репозиторий не хранит
> готовых эталонов — их собирает пользователь своими ключами (см. Фазу 0.3);
> `refs/samples/` содержит несколько демонстрационных эталонов как пример
> формата.

---

## Содержание

1. [Когда применять этот гайд](#1-когда-применять-этот-гайд)
2. [Что вы получите на выходе](#2-что-вы-получите-на-выходе)
3. [Предварительные требования](#3-предварительные-требования)
4. [Фаза 0 — Подготовка](#фаза-0--подготовка)
5. [Фаза 1 — Discovery: что провайдер реально отдаёт](#фаза-1--discovery-что-провайдер-реально-отдаёт)
6. [Фаза 2 — Бюджет: оценка стоимости до запуска](#фаза-2--бюджет-оценка-стоимости-до-запуска)
7. [Фаза 3 — Верификация](#фаза-3--верификация)
8. [Фаза 4 — Интерпретация verdict'а](#фаза-4--интерпретация-verdictа)
9. [Фаза 5 — Мониторинг дрейфа](#фаза-5--мониторинг-дрейфа)
10. [Шпаргалка по флагам](#шпаргалка-по-флагам)
11. [Типовые сценарии](#типовые-сценарии)
12. [Частые ошибки](#частые-ошибки)

---

## 1. Когда применять этот гайд

Применяйте, когда нужно ответить на любой из вопросов:

- «Честный ли провайдер X? Реально ли он отдаёт `claude-opus-5`, как заявляет?»
- «Два провайдера A и B заявляют одну модель — кто из них (если кто-то) подменяет?»
- «Провайдер был нормален месяц назад — не сменил ли он модель молча (дрейф)?»
- «Каталог провайдера из 50 моделей — какие из них реальные, а какие муляжи?»

**Не применяйте**, если ваша задача — спросить модель «кто ты?» (тривиально
подделывается системным промптом), сравнить только латентность, или доверять
полю `model` в ответе (полностью контролируется провайдером). Метод измеряет
**поведение**, а не самоидентификацию.

## 2. Что вы получите на выходе

- **Verdict** на каждую проверенную модель: `MATCH` / `UNCERTAIN` / `MISMATCH`
  с числовой JSD (дивергенция Дженсена–Шеннона ∈ [0,1]).
- **Forensics-флаги** — *почему* мог возникнуть MISMATCH: кэширование ответов,
  скрытый системный промпт (биллинг-паддинг), пул бэкендов под одним именем.
- **Воспроизводимые артефакты**: JSON verdict на stdout, HTML-отчёт, запись в
  локальной history DB (для последующего diff'а и мониторинга дрейфа).

Всё хранится локально; ключи **никогда** не пишутся на диск.

## 3. Предварительные требования

- Установленный CLI: `pip install .` (или `pip install -e .` для разработки).
- Smoke-тест без сети: `PYTHONPATH=src python -m pytest` (201 тест).
- **Эталон для целевой модели.** Эталоны не входят в репозиторий — их
  собирает пользователь своими ключами с доверенного endpoint (см. Фазу
  0.3). Формат эталона показан на демонстрационных файлах в `refs/samples/`.

**Рекомендуемый опорный пул frontier-моделей** (соберите эталоны для тех,
которые собираетесь проверять; полный список — в
[`refs/frontier_models.md`](./refs/frontier_models.md)):

| Лаборатория | Модели |
|---|---|
| OpenAI | GPT-5.6 Sol / Terra / Luna, GPT-OSS 120B |
| Anthropic | Claude Opus 5 / Sonnet 5, Claude Opus 4.8 / Sonnet 4.6 |
| Google | Gemini 3.6 / 3.5 Flash, Gemini 3.5 Flash-Lite |
| xAI | Grok 4.5 |
| Moonshot | Kimi K3 |
| Z.ai | GLM 5.2 |
| Alibaba | Qwen3-6-35B-A3B |

---

## Фаза 0 — Подготовка

### 0.1. Задайте ключ тестируемого провайдера в env

Ключ **никогда** не передаётся как аргумент и не пишется в файлы — только имя
env-переменной. Это конвенция проекта (см. AGENTS.md §3).

```bash
export SUSPECT_KEY=sk-...        # ключ проверяемого провайдера
export VENICE_API_KEY=sk-...     # только если нужно (пере)собирать эталон
export LFV_DB_PATH=$(pwd)/refs/history.db   # общая БД запусков (опционально)
```

Проверьте, что ключ задан, не выводя его:
```bash
echo "${SUSPECT_KEY:+set}"
```

### 0.2. Определите base URL провайдера

Должен быть OpenAI-совместимым и заканчиваться на `/v1` (или эквивалент).
Клиент нормализует URL автоматически: если передать `https://api.x.com/v1`,
запрос пойдёт на `https://api.x.com/v1/chat/completions`.

```bash
SUSPECT_URL=https://api.suspect-provider.com/v1
```

### 0.3. (Если нужно) Соберите эталон с доверенного endpoint

Если эталона для целевой модели ещё нет, соберите его с **официального** или
наиболее доверенного endpoint (для frontier-моделей это Venice, см. введение).

```bash
llm-fingerprint collect \
  --base-url https://api.venice.ai/api/v1 --api-key-env VENICE_API_KEY \
  --model <model-id> --out refs/<model-id>.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --extra-body '{"venice_parameters":{"include_venice_system_prompt":false}}'
```

**Усиление эталона через pooling.** Эталон надёжнее, если собрать два
независимых замера по 50 семплов (`collect` + `self-verify`) и объединить их
распределения в один эталон на ~100 ответов. Это снижает дисперсию эталона
вдвое и даёт более robust baseline. Объединить можно, просуммировав
распределения probe вручную (формат эталона — простой JSON с полями
`distributions`, `samples`, `probes`; см. пример в `refs/samples/`).

> **Почему именно эти флаги для Venice-эталонов**: frontier-модели — reasoning
> (нужен `max_tokens≥128`), Venice инжектит скрытый промпт (нужен `--extra-body`
> для его отключения), L-tier лимит 60 RPM (нужен `--rate-limit-rpm 55`). Готовые
> команды `collect` и примечание про reasoning-модели — в
> [`refs/frontier_models.md`](./refs/frontier_models.md).

---

## Фаза 1 — Discovery: что провайдер реально отдаёт

Прежде чем тратить бюджет на полный verify, убедитесь, что провайдер вообще
обслуживает заявленную модель и в каком виде. **Дешёво: 1 запрос на модель.**

### 1.1. Узнайте каталог моделей

Если у провайдера есть `GET /models`, получите каталог простым запросом:

```bash
curl -sS "$SUSPECT_URL/models" \
  -H "Authorization: Bearer \"${SUSPECT_KEY}\"" \
  | python -c "import sys,json; d=json.load(sys.stdin); [print(m['id']) for m in d.get('data',[])]" \
  > models.txt
```

Фильтруйте текстовые chat-модели вручную (отбрасывайте embedding/image/tts).

### 1.2. Smoke-test каждой кандидатной модели

Отправьте один probe и проверьте, что вернулся HTTP 200 + непустой `content`.
Это отсеет 404, «coming soon», и модели в неподходящем режиме **до** траты
бюджета на 200–400 запросов. Один запрос на модель:

```bash
curl -sS "$SUSPECT_URL/chat/completions" \
  -H "Authorization: Bearer \"${SUSPECT_KEY}\"" \
  -H "Content-Type: application/json" \
  -d '{"model":"<id>","messages":[{"role":"user","content":"ping"}],"max_tokens":8}' \
  | python -c "import sys,json; d=json.load(sys.stdin); print('OK' if d.get('choices') else 'EMPTY', d.get('choices',[{}])[0].get('message',{}).get('content',''))"
```

**Критерий пригодности:** `OK`, status 200, ответ есть. Если провайдер требует
особых полей (как Venice — `venice_parameters`), smoke-test пока этого не
учитывает; используйте его как первичный фильтр, а точные настройки — в Фазе 3.

### 1.3. Зафиксируйте scope

Запишите список моделей, которые будете проверять, и сопоставьте их с готовыми
эталонами:

```
модель у провайдера   →  эталон
foo-claude-opus-5     →  refs/claude-opus-5.json
foo-gpt-5.6           →  refs/openai-gpt-56-sol.json
...
```

Если ID моделей у провайдера отличаются от Venice (что типично) — это нормально,
`verify` сравнивает по **поведению**, а не по ID. Главное — чтобы обе стороны
обслуживали одну и ту же реальную модель.

---

## Фаза 2 — Бюджет: оценка стоимости до запуска

**Никогда не запускайте платный verify, не оценив счёт.** Используйте dry-run.

```bash
llm-fingerprint collect \
  --base-url $SUSPECT_URL \
  --model <suspect-model-id> \
  --samples 50 --reasoning on --max-tokens 128 \
  --dry-run --models-file refs/suspect/_models_raw.json
# или с явными ценами, если /models не отдаёт прайс:
#   --price-in 5 --price-out 25
```

На stdout — JSON с прогнозом токенов и долларов (верхняя граница, т.к. output
ограничен `max_tokens`); на stderr — человекочитаемый отчёт.

**Эмпирические ориентиры** (ориентировочно, по ценам frontier-моделей):

| Режим | Запросов на модель | Типичная стоимость (collect+verify) |
|---|---|---|
| 8-probe × 50 samples | 400 | $0.3–4.0 в зависимости от модели |
| 4-probe × 50 samples | 200 | вдвое дешевле, часто сильнее по сигналу |

**Выбор батареи probe** (см. исследование §3.5): для большинства проверок
достаточно 4 сильных probe `num1000 letter color month` — они несут ~80%
различительного сигнала и **усиливают** JSD на 45% относительно полной батареи,
при этом требуя вдвое меньше запросов. Полная батарея нужна только для
максимальной чувствительности к близким тиям (Sol↔Luna) в режиме повышенной
выборки.

---

## Фаза 3 — Верификация

### 3.1. Базовый verify одной модели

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

- `--reference` — путь к доверенному эталону (или опустите и положите эталоны в
  `--ref-dir refs`; тогда сработает auto-lookup по имени модели).
- `--rate-limit-rpm` — proactive throttle. Установите **ниже** RPM-лимита
  провайдера (Venice L-tier 60 → 55). На 429 клиент сам прочитает `Retry-After`.
- `--extra-body` — только если провайдер требует особых полей. Для Venice это
  отключение скрытого промпта; для подозреваемого провайдера обычно не нужно —
  вы измеряете его «как есть».
- `--save-raw --redact-raw` — сохранить ответы для аудита, замаскировав сырой
  текст (для-shared DB). Канонические ключи сохраняются, сырой текст — нет.
- `--reasoning on --max-tokens 128` — обязательно для reasoning-моделей
  (все frontier-модели Venice). Иначе `content` пустой, распределение sparse.

### 3.2. Auto-lookup (без явного --reference)

Если эталоны лежат в `refs/` и модель у провайдера называется так же,
как у опорного источника, можно опустить `--reference`:

```bash
llm-fingerprint verify \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --model claude-opus-5 \
  --ref-dir refs \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55
# сам найдёт refs/claude-opus-5.json
```

### 3.3. Сравнение двух провайдеров напрямую (без файла эталона)

Если у вас есть два провайдера A и B, и ни у одного нет эталона, сравните их
друг с другом live (live cross-reference):

```bash
llm-fingerprint verify \
  --base-url https://api.provider-a.com/v1 --api-key-env A_KEY \
  --model <id> \
  --ref-base-url https://api.provider-b.com/v1 --ref-model <id> \
  --ref-api-key-env B_KEY \
  --samples 50 --reasoning on --max-tokens 128
```

**Оговорка:** низкий JSD здесь означает «оба одинаковы» — но одинаково genuine
**или** одинаково фейковые. Для однозначного вывода нужен третий, доверенный
эталон (Venice).

### 3.4. Пакетный аудит каталога провайдера

Проверить сразу все модели из `models.txt` (по id на строку, `#` — комментарии):

```bash
llm-fingerprint audit \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --models-file models.txt \
  --reference-dir refs \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --report reports/suspect/audit.html
```

На stdout — сводка `{"total":N,"match":N,"uncertain":N,"mismatch":N,"rows":[...]}`;
каждый run отдельно записывается в history DB.

---

## Фаза 4 — Интерпретация verdict'а

### 4.1. Чтение JSON verdict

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

| Поле | Что значит | На что смотреть |
|---|---|---|
| `verdict` | MATCH / UNCERTAIN / MISMATCH | Главный сигнал. |
| `jsd_mean` | Средняя JSD vs эталон | Число за verdict'ом. |
| `jsd_vs_reference` | JSD по каждому probe | Какие probe разошлись — подсказка «что именно» отличается. |
| `forensics.flags` | Список строк | **Читайте их.** Объясняют *почему* MISMATCH. |
| `warnings` | Caveats | Напр. `temperature != 1.0`, low samples. |

### 4.2. Пороги verdict

| JSD | Verdict | Интерпретация |
|---|---|---|
| ≤ 0.25 | ✅ **MATCH** | Поведение совпадает с эталоном. Подмены не обнаружено. |
| 0.25 – 0.35 | ⚠️ **UNCERTAIN** | Неопределённо. Повысьте samples до 100+, перепроверьте. |
| > 0.35 | ❌ **MISMATCH** | Сильное свидетельство подмены/квантизации/дрейфа. Читайте flags. |

### 4.3. Forensics-флаги и их значение

- `low uniqueness (...) -> likely caching` — на каком-то probe один ответ
  доминирует. **Контекстно:** если так ведёт себя и эталон (напр. GPT-5.6 Sol
  всегда отвечает «q» на letter) — это нормальный детерминизм модели, не кэш.
  Если же детерминизм появился **только у подозреваемого** — возможен кэш.
- `reported prompt tokens (N) >> expected (M) -> hidden system prompt` —
  провайдер инжектит свой промпт. Это биллинг-паддинг или обёртка (как у Venice,
  но Venice её отключает по `--extra-body`; у подозреваемого вы измеряете как есть).
- `high split-half JSD (...) -> possible pool of different backends` — ответы
  модели нестабильны между первой и второй половиной выборки. Возможно, под
  одним ID крутится пул разных моделей.

### 4.4. Что говорит каждый verdict

- **MATCH** → «Ответы провайдера совпадают с эталонным фингерпринтом. На данный
  момент признаков подмены не обнаружено.» **Оговорка:** это не доказательство
  подлинности — изощрённый клон может имитировать распределение. Но для
  большинства практических случаев это надёжный сигнал.
- **UNCERTAIN** → «Неопределённо. Перезапустите с `--samples 100` и фокусом на
  сильных probe (`--probes num1000 letter color month`). При возможности соберите
  свежий эталон.»
- **MISMATCH** → «Сильное свидетельство, что обслуживаемая модель отличается от
  заявленной. Читайте `forensics.flags`, чтобы отличить мошенничество
  (кэш/пул/паддинг) от добросовестных причин (квантизация, silent update,
  скрытый промпт).»

**Всегда озвучивайте оговорку:** MISMATCH ≠ мошенничество. Квантизация, тихие
обновления или инъекция промпта могут сместить JSD без чьего-либо обмана.

---

## Фаза 5 — Мониторинг дрейфа

Verdict может измениться со временем (молчаливое обновление модели). History DB
хранит каждый run и позволяет ловить дрейф.

```bash
# Все запуски одной модели у одного провайдера
llm-fingerprint history list --model <id> --base-url $SUSPECT_URL

# Полный разбор одного запуска (с сырыми ответами, если был --save-raw)
llm-fingerprint history show <run_id> --samples

# Пересчитать JSD между любыми двумя прошлыми запусками (кто выглядел «настоящим»?)
llm-fingerprint history diff <run_a> <run_b>

# Временной ряд JSD для мониторинга дрейфа (старые→новые)
llm-fingerprint history drift --model <id> --base-url $SUSPECT_URL
```

Для production-мониторинга настройте периодический запуск verify (через cron
или любой планировщик задач) и следите за серией `history drift`: скачок JSD
или смена verdict'а на MISMATCH — триггер к разбирательству.

---

## Шпаргалка по флагам

| Флаг | Тип | Default | Назначение |
|---|---|---|---|
| `--base-url` | str | — | URL провайдера (заканчивается на `/v1`). |
| `--api-key-env` | str | `""` | **Имя** env-переменной с ключом (не сам ключ). |
| `--model` | str | — | ID модели у проверяемого провайдера. |
| `--reference` | path | — | Файл эталона (`refs/<model>.json`). |
| `--ref-dir` | path | `refs` | Каталог для auto-lookup эталона. |
| `--samples` | int | 25 | Сэмплов на probe. **50+** для критических verdict'ов. |
| `--probes` | id… | все | Подмножество: `num1000 letter color month` для быстрой/сильной проверки. |
| `--reasoning` | on\|off | off | `on` для reasoning-моделей (все frontier). |
| `--max-tokens` | int | 16 | `128` для reasoning-моделей. |
| `--rate-limit-rpm` | int | — | Proactive throttle (Venice L-tier 60 → 55). |
| `--extra-body` | JSON | — | Провайдер-специфичные поля тела запроса. |
| `--report` | path | — | HTML-отчёт. |
| `--save-raw`/`--redact-raw` | flag | off | Сохранить ответы для аудита (замаскировав сырой текст). |
| `--no-history` | flag | off | Не записывать run в DB. |

Полный список — в [docs/cli-reference.md](./docs/cli-reference.md).

---

## Типовые сценарии

### Сценарий A: «Дешёвый реселлер Claude Opus 5 — настоящее ли оно?»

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

`MATCH` → скорее всего настоящее. `MISMATCH` + флаг `likely caching` → возможно,
реселлер кэширует ответы. `MISMATCH` + `pool of different backends` → под одним
именем крутится рандомный набор моделей.

### Сценарий B: «Подмена тира — продают GPT-5.6 Sol, а отдают Luna»

Тии GPT-5.6 близки (JSD 0.13–0.36), поэтому нужна максимальная чувствительность:

```bash
llm-fingerprint verify \
  --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --model openai-gpt-56-sol \
  --reference refs/openai-gpt-56-sol.json \
  --samples 100 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55
# samples=100 (не 50!) + полная батарея probe (без --probes) для макс. сигнала
```

`UNCERTAIN` здесь — серьёзный сигнал: перепроверьте, и при подтверждении
требуйте от провайдера объяснений.

### Сценарий C: «Аудит всего каталога провайдера»

```bash
# 1. Получить каталог (см. Фазу 1.1) -> models.txt
curl -sS "$SUSPECT_URL/models" \
  -H "Authorization: Bearer \"${SUSPECT_KEY}\"" \
  | python -c "import sys,json; d=json.load(sys.stdin); [print(m['id']) for m in d.get('data',[])]" \
  > models.txt
# 2. Smoke-test отсеять 404 (см. Фазу 1.2) для каждой модели из models.txt
# 3. Список рабочих моделей в models.txt, затем:
llm-fingerprint audit --base-url $SUSPECT_URL --api-key-env SUSPECT_KEY \
  --models-file models.txt --reference-dir refs \
  --samples 50 --reasoning on --max-tokens 128 --rate-limit-rpm 55 \
  --report reports/suspect/audit.html
```

Сводка покажет долю MATCH/UNCERTAIN/MISMATCH по всему каталогу.

---

## Частые ошибки

1. **Понизить `temperature` «для детерминизма».** Это **убивает** сигнал — весь
   метод построен на разнообразии ответов при `temperature=1.0`. Никогда не
   меняйте, если не понимаете последствий.
2. **Взять < 25 samples «для скорости».** JSD становится шумным. Минимум 25,
   для критических verdict'ов — 50+, для близких тиров — 100+.
3. **Забыть `--reasoning on --max-tokens 128` для reasoning-модели.** При
   `max_tokens=16` `content` возвращается пустым (токены уходят в скрытый
   reasoning), распределение sparse, verdict мусорный.
4. **Доверять полю `model` в ответе.** Это строка, полностью контролируемая
   провайдером. Метод её не читает.
5. **Хранить ключ в истории команд/файлах.** Только `--api-key-env`. History DB
   хранит *имя* env-переменной, никогда значение.
6. **Приравнять MISMATCH к мошенничеству.** Это свидетельство, а не приговор.
   Квантизация, silent update, скрытый промпт — добросовестные причины. Читайте
   `forensics.flags` и озвучивайте оговорку.
7. **Не отключить обёртку при сборе эталона.** Если эталон собран с активной
   обёрткой провайдера (как Venice без `--extra-body`), `prompt_tokens` будет
   ~1800 вместо ~23 — forensics будет флагать hidden_system_prompt у эталона, что
   маскирует реальный сигнал при сравнении.

---

## См. также

- [SKILL.md](./SKILL.md) — playbook для AI-агента (auto-trigger skill).
- [docs/cli-reference.md](./docs/cli-reference.md) — machine-readable CLI-контракт.
- [refs/frontier_models.md](./refs/frontier_models.md) — эталонный пул моделей и
  готовые команды; §4 — Venice-mapping и особенности.
- [AGENTS.md](./AGENTS.md) — ориентация для AI-агентов в репозитории.
