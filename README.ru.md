# LLM Fingerprint Verify

[![MIT + NO CLAUDE (MITNC-1.0)](https://img.shields.io/badge/License-MIT%20%2B%20NO%20CLAUDE-red.svg)](./LICENSE)

> **Чёрный ящик: проверка провайдеров LLM — подменяют ли они модели?**

**Языки:** [English version](./README.md) · Русская версия (текущая)

Вы платите за `claude-opus-4-8` — но действительно ли получаете его? Всё больше
реселлеров, агрегаторов и «теневых» API подменяют модель, квантуют её, кэшируют
ответы или накручивают биллинг скрытыми системными промптами. Этот инструмент
не *спрашивает* модель, кто она (это тривиально подделывается). Он **измеряет её
поведение** и сравнивает статистический отпечаток с доверенным эталоном.

LLM не умеют генерировать истинную случайность. Каждая модель имеет устойчивый
уникальный сдвиг на простых вероятностных промптах («назови случайное число от 1
до 100», «назови случайный цвет», «подбрось монету»). При `temperature=1.0`
распределение ответов — это отпечаток. Два хоста одной модели дают похожие
распределения; две разные модели — непохожие. Мерой непохожести служит
**расхождение Дженсена–Шеннона (JSD)**:

| JSD          | Вердикт        |
|--------------|----------------|
| ≤ 0.25       | ✅ MATCH (совпадение)       |
| 0.25 – 0.35  | ⚠️ UNCERTAIN (неопределённо)   |
| > 0.35       | ❌ MISMATCH (подмена)    |

---

## Ключевые возможности

- **Ядро без зависимостей.** CLI работает только на стандартной библиотеке
  Python (`urllib`, `json`, `math`, `collections`). `pip install` — и готово.
- **Батарея из 8 проб** (расширяемо до 40): `num100`, `num1000`, `color`,
  `coin`, `letter`, `weekday`, `month`, `dice` — у каждой известная
  различающая сила.
- **Модуль криминалистики (forensics)** обнаруживает то, чего не видит сам JSD:
  кэширование ответов, накрутку биллинга через токен-паддинг, скрытые системные
  промпты и пулинг бэкендов под одним именем модели.
- **Четыре команды**: `verify`, `collect`, `audit`, `history` — JSON на stdout,
  прогресс на stderr, опциональные автономные HTML-отчёты.
- **История запусков**: каждый запуск пишется в локальную SQLite-БД, поэтому
  можно сравнивать провайдеров, ловить дрейф и пересчитывать разность (diff)
  любых двух прошлых запусков по сохранённым распределениям.
- **Портативность между провайдерами**: работает как с лояльными (OpenAI,
  OpenRouter), так и со строгими (Venice) валидаторами — suppression
  reasoning-моделей автоматически откатывается, если эндпоинт отвергает поле.
  `--rate-limit-rpm` держит вас под RPM-потолком; при 429 клиент учитывает
  `Retry-After` / `x-ratelimit-reset-requests`. `--extra-body` прокидывает
  поля провайдера (например, срезает инжектированный Venice системный промпт).
- **Учёт стоимости**: `collect --dry-run` предсказывает долларовую + токеновую
  стоимость прогона *до* траты бюджета, разрешая цены из сохранённого ответа
  `/models`.
- **Готово для агентов**: в комплекте `AGENTS.md`, `SKILL.md`, машиночитаемый
  [`docs/cli-reference.md`](./docs/cli-reference.md) и пошаговое руководство
  [`PROVIDER_TESTING_GUIDE.ru.md`](./PROVIDER_TESTING_GUIDE.ru.md) для проверки
  любого нового провайдера — чтобы AI-агенты (и люди) могли вести инструмент от
  начала до конца. См. рабочий процесс collect → self-verify → verify в
  [`examples/verify_provider.sh`](./examples/verify_provider.sh).

---

## Установка

```bash
# Базовый CLI — без зависимостей.
pip install .

# С поддержкой YAML-конфигов.
pip install .[yaml]

# Разработка / тестирование.
pip install .[dev]
```

Требуется Python 3.10+.

---

## Быстрый старт

### 1. Собрать эталон с доверенного эндпоинта

```bash
export ANTHROPIC_KEY=sk-ant-...
llm-fingerprint collect \
  --base-url https://api.anthropic.com/v1 \
  --api-key-env ANTHROPIC_KEY \
  --model claude-opus-4-8 \
  --out ./refs/claude-opus-4-8.json
```

### 2. Проверить подозрительного провайдера

```bash
export SUSPICIOUS_KEY=sk-...
llm-fingerprint verify \
  --base-url https://api.suspicious-provider.com/v1 \
  --api-key-env SUSPICIOUS_KEY \
  --model claude-opus-4-8 \
  --reference ./refs/claude-opus-4-8.json
```

Вывод (JSON на stdout):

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

### 3. Живое кросс-сравнение (два агрегатора, без файла эталона)

```bash
llm-fingerprint verify \
  --base-url https://api.provider-a.com/v1 --api-key-env A_KEY \
  --model claude-opus-4-8 \
  --ref-base-url https://api.provider-b.com/v1 \
  --ref-model claude-opus-4-8 \
  --ref-api-key-env B_KEY
```

### 4. Пакетный аудит всех моделей провайдера

```bash
llm-fingerprint audit \
  --base-url https://api.popusk.com/v1 \
  --api-key-env POPUSK_KEY \
  --models-file ./models.txt \
  --reference-dir ./refs/ \
  --report ./audit-report.html
```

### 5. Предпросмотр стоимости до траты бюджета (пример Venice)

Reasoning-модели, обслуживаемые через агрегаторы (Venice проксирует GPT-5.6 /
Claude 5 / Gemini 3.x), требуют `--reasoning on --max-tokens 128`, а Venice
инжектирует скрытый системный промпт примерно на ~1800 токенов. Сначала
оцените счёт, затем собирайте:

```bash
export VENICE_API_KEY=...
# Сначала сохраните ответ /models (нужен для --dry-run, чтобы разрешить цены).
curl -sS https://api.venice.ai/api/v1/models \
  -H "Authorization: Bearer \"${VENICE_API_KEY}\"" > models_raw.json

# Предсказать стоимость по сохранённому ответу — без chat-вызовов API.
llm-fingerprint collect \
  --base-url https://api.venice.ai/api/v1 --api-key-env VENICE_API_KEY \
  --model openai-gpt-56-sol --samples 50 --reasoning on --max-tokens 128 \
  --dry-run --models-file models_raw.json

# Затем собрать по-настоящему, с троттлингом под потолком 60 RPM и срезанным враппером.
llm-fingerprint collect \
  --base-url https://api.venice.ai/api/v1 --api-key-env VENICE_API_KEY \
  --model openai-gpt-56-sol --out refs/openai-gpt-56-sol.json \
  --samples 50 --reasoning on --max-tokens 128 \
  --rate-limit-rpm 55 \
  --extra-body '{"venice_parameters":{"include_venice_system_prompt":false}}'
```

---

## Наполнение эталонов

Эталоны **собирает сам пользователь** (ваши ключи — ваша ответственность). Три
источника, от лучшего к худшему:

1. **Самостоятельно собранные** — запустите `collect` против официального API.
   Высочайшее качество.
2. **Датасет Zenodo** (CC-BY-4.0, 176 моделей × 15 задач × 4 языка) —
   конвертация публичного датасета во внутренний формат `refs/<model>.json`
   (ответы каждой модели превращаются в нормализованные распределения проб).
3. **Живое кросс-сравнение** — напрямую сравнить два агрегатора
   (`--ref-base-url`).

Автопоиск (`verify` без `--reference`) находит подходящий эталон по имени
модели в `--ref-dir` (по умолчанию `./refs`).

См. рабочий процесс collect → self-verify → verify, адаптируемый под любой
OpenAI-совместимый эндпоинт, в
[`examples/verify_provider.sh`](./examples/verify_provider.sh).

---

## История запусков и кросс-сравнение

Каждый запуск `verify` и `audit` записывается в локальную базу SQLite, чтобы
можно было сравнивать провайдеров, отслеживать дрейф во времени и проверять
прошлые вердикты.

- **БД по умолчанию**: `~/.llm-fingerprint/history.db` (переопределить через
  `--db` или `$LFV_DB_PATH`).
- **Что хранится**: вердикт, JSD по пробам, криминалистика, предупреждения и
  живые распределения (чтобы любые два запуска можно было честно пересчитать
  через JSD). Сырой текст ответов — опционально (`--save-raw`) и может быть
  редатирован (`--redact-raw`).
- **API-ключи никогда не сохраняются** — только *имя* env-переменной, которая
  их содержала.

```bash
# Список недавних запусков
llm-fingerprint history list --model claude-opus-4-8

# Полный разбор одного запуска (включая захваченные семплы)
llm-fingerprint history show <run_id> --samples

# Пересчёт JSD между двумя сохранёнными запусками (кто выглядел настоящим?)
llm-fingerprint history diff <run_a> <run_b>

# Временной ряд JSD для мониторинга дрейфа (старые→новые)
llm-fingerprint history drift --model claude-opus-4-8 --base-url https://api.x/v1
```

---

## Пороги вердикта и ограничения

| JSD          | Интерпретация                        |
|--------------|--------------------------------------|
| ≈ 0.14       | Та же модель, тот же хост            |
| ≈ 0.23       | Та же модель, другой хост            |
| ≈ 0.46       | Разные модели                        |

**О чём помнить:**

- **Температура обязана быть 1.0.** Более низкие температуры разрушают сигнал;
  инструмент предупредит, если задать иначе.
- **Reasoning-модели** требуют `max_tokens ≥ 128` и нормализации финального
  ответа.
- **MISMATCH ≠ мошенничество.** Квантование, тихие обновления или скрытый
  системный промпт могут сдвинуть JSD. Флаги forensics помогают различить.
- **Размер выборки важен.** Минимум 25 на пробу; 50+ для критичных вердиктов.

См. подробный пример «от начала до конца» (collect → self-verify → verify) в
[`examples/verify_provider.sh`](./examples/verify_provider.sh) и полный
контракт CLI — в [`docs/cli-reference.md`](./docs/cli-reference.md).

---

## Разработка

```bash
pip install .[dev]
PYTHONPATH=src python -m pytest            # 201 тест, без сети, без ключей
PYTHONPATH=src python -m pytest --cov=llm_fingerprint
```

Тестовый набор использует мок-сервер, совместимый с OpenAI, внутри процесса
(стандартный `http.server`), поэтому весь конвейер
`collect → compare → forensics → verdict` прогоняется целиком без реальных
API-ключей и трат.

---

## Структура проекта

```
src/llm_fingerprint/   ядро без зависимостей + CLI (MVP..v1.2)
  jsd.py               расхождение Дженсена–Шеннона, split-half, вердикты
  probes.py            батарея из 8 проб + поведенческие пробы
  normalize.py         канонизация ответов (хрупкое место)
  forensics.py         детекция кэширования / паддинга / пулинга
  api.py               urllib OpenAI-совместимый клиент (suppression fallback, rate-limit)
  engine.py            collect → compare → forensics → verdict
  pricing.py           оценка стоимости: разбор цен /models, предсказание $ + токенов
  history.py           БД истории запусков (runs/run_samples), diff, drift, redaction
  references.py        хранение эталонов, автопоиск, конвертация Zenodo
  report_json.py       JSON-вывод (контракт спецификации §5, компактный)
  report_html.py       автономные HTML + inline-SVG отчёты (v1.1)
  config.py            YAML-конфиг аудита (v1.1)
  advanced.py          alignment / glitch-token / logprobs пробы (v1.2)
  cli.py               argparse: verify / collect / audit / history
examples/              provider-нейтральный пример verify-provider.sh
tests/                 unit + интеграция с мок-API (без сети, без ключей)
refs/samples/          кураторские эталонные отпечатки (примеры данных)
```

---

## Лицензия

- **Код и документация** распространяются по [лицензии MIT + NO CLAUDE (MITNC-1.0)](./LICENSE).
  Эта лицензия с доступным исходным кодом (source-available) даёт права,
  аналогичные MIT, всем, кроме Anthropic и других сторон, указанных в разделе 2.
  Независимые пользователи могут выбирать любые инструменты для собственных
  задач, не связанных с деятельностью Anthropic.
- **Датасет Zenodo:** CC-BY-4.0.
- **Эталоны:** собраны пользователем.
