# Реестр крупных работодателей РФ и проникновение КЭДО

![Крупные работодатели и кадровый ЭДО](docs/cover.png)

[![CI](https://github.com/nastkalugi3/kedo-employer-registry/actions/workflows/ci.yml/badge.svg)](https://github.com/nastkalugi3/kedo-employer-registry/actions/workflows/ci.yml)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/nastkalugi3/kedo-employer-registry/blob/main/notebooks/stage1_calculations.ipynb)
[![Dashboard](https://img.shields.io/badge/dashboard-Yandex%20DataLens-1f5c99)](https://datalens.yandex/cu1kv4i9oubwu)
![Python](https://img.shields.io/badge/python-3.11%2B-3776ab)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

Кейс WEI Group (практический кейс Нетологии для аналитиков данных), **этап 1**: найти источники и способы
автоматизации, проверить их на пилоте и оценить полный сбор базы работодателей России от 2 000 сотрудников
с сегментацией ME / L / LE и сведениями об использовании кадрового электронного документооборота (КЭДО).

**Результат:** воспроизводимый конвейер из открытых данных, пилотный реестр на 590 ИНН, классификация
признаков КЭДО со ссылками на источники, план полного объёма с оценкой трудозатрат и публичный дашборд.

*In English: a reproducible open-data pipeline and pilot registry of Russian employers with 2,000+ staff and
their adoption of electronic HR document workflows — see the [English summary](#english-summary).*

[![Дашборд DataLens: обзор пилота](docs/img/dashboard_overview.jpg)](https://datalens.yandex/cu1kv4i9oubwu)

## Ключевые результаты

| Пункт задания | Что получено |
|---|---|
| 1.1 База юрлиц | 590 ИНН из открытых данных ФНС, обогащены через DaData: 469 действующих, ОКВЭД у 97,1 %, СЧР за 2025 год у 379 |
| 2.1 Отбор и сегменты | Из 26 групп пилота 18 кандидатов от 2 000 сотрудников, из них 16 — LE (от 10 000) |
| 3.1 КЭДО | У 11 из 18 кандидатов признаки внедрения уровня 2–3 — 61,1 % (95 % ДИ Уилсона 39–80 %); 29 свидетельств с датой, фрагментом и ссылкой |
| Подход | Сравнены 4 способа поиска КЭДО на 32 запросах; рекомендован комбинированный процесс ФНС → DaData → отчёты групп → кейсы и вакансии |
| Оценка полного объёма | 39–391 человеко-день, базовый сценарий 113 (≈22 недели одного аналитика); платный тариф DaData «Максимальный» — 56 000 ₽/год |
| 4.1 Дашборд | [Yandex DataLens](https://datalens.yandex/cu1kv4i9oubwu): 4 вкладки и все фильтры задания — численность и сегмент, отрасль, выручка, регион, тип группы, статус и бренд КЭДО |

Доля 61,1 % относится к целевой выборке крупных групп и **не является оценкой рынка**.

<p>
  <img src="docs/img/kedo_status.png" width="49%" alt="Статус КЭДО 18 кандидатов">
  <img src="docs/img/labour_scenarios.png" width="49%" alt="Сценарии трудозатрат полного объёма">
</p>

## Как устроено

```mermaid
flowchart LR
    A["Открытые данные ФНС<br/>СЧР, доходы"] --> B["Очередь ИНН<br/>фильтр по СЧР"]
    B --> C["DaData<br/>статус, ОКВЭД, регион"]
    C --> D["Реестр v3.3<br/>590 ИНН"]
    D --> E["Связи владения<br/>и периметры групп"]
    F["Кейсы вендоров, СМИ,<br/>вакансии hh.ru и «Работа России»"] --> G["Свидетельства КЭДО<br/>статус 0–3, бренд, дата"]
    E --> H["Витрины DL39"]
    G --> H
    H --> I["Дашборд DataLens"]
    H --> J["Ноутбук сверки"]
```

Каждый этап — отдельный скрипт в `scripts/`, который читает сохранённый снимок и пишет CSV в `data/`.
Живые запросы к API выключены по умолчанию: для повтора анализа ключи не нужны.

**Проверка.** 71 тест (`tests/`); аудит `scripts/audit_release_v38.py` заново выполняет 10 этапов и сверяет
29 результатов по SHA-256; [ноутбук расчётов](notebooks/stage1_calculations.ipynb) пересчитывает показатели
кодом и сверяет их с опубликованной Google-таблицей — 96 показателей и 18 783 ячейки данных дашборда совпадают.

## Запуск

```bash
git clone https://github.com/nastkalugi3/kedo-employer-registry.git
cd kedo-employer-registry
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m pytest -q                                   # 71 тест
python scripts/audit_release_v38.py                   # 10 этапов, 29 результатов по SHA-256
python datalens_v39/build_datalens.py . --out dl39    # витрины дашборда DL39_*
```

Проверено на Python 3.13 с версиями из `requirements.txt`. Ноутбук расчётов открывается в Colab кнопкой выше:
«Среда выполнения» → «Выполнить все».

## Структура

| Путь | Содержимое |
|---|---|
| `scripts/` | этапы конвейера: сборка пилота, проверка v3, ФНС, DaData, граф владения, периметры, поиск КЭДО, аудит |
| `src/wei_kedo/` | правила: сегменты ME/L/LE, статусы КЭДО, фильтр «КЭДО ≠ B2B-ЭДО», численность без двойного учёта |
| `data/` | сохранённые снимки всех этапов (raw → review_v3 → enrichment_v33 → perimeter_v36 → pilot_v37) |
| `datalens_v39/` | сборка витрин дашборда и инструкция по DataLens |
| `notebooks/` | `stage1_calculations.ipynb` — расчёты и сверка; остальные — исторические ноутбуки пилота |
| `tests/` | тесты правил, инвариантов реестра и воспроизводимости |
| `docs/history/` | журнал версий методики v2 → v3.8 |

## Данные и источники

- **ФНС, открытые данные:** среднесписочная численность и доходы/расходы юрлиц; в репозитории — отфильтрованный
  снимок (полная выгрузка 36 МБ не включена).
- **DaData** (`findById/party`): юридический статус, ОГРН, ОКВЭД и регион из ЕГРЮЛ. Права на данные сервиса
  принадлежат DaData и правообладателям; в репозитории — только поля, нужные для воспроизведения.
- **Открытые источники о КЭДО:** кейсы поставщиков, СМИ, отчёты групп, вакансии; у каждого свидетельства есть
  ссылка, дата и фрагмент (`data/review_v3/evidence_v3.csv`, `data/perimeter_v36/kedo_sources.csv`).
- Персональные данные не собирались; ключи API не хранятся (`.env` в `.gitignore`).

## Ограничения

- Пилот — целевая выборка крупных групп, а не случайная выборка рынка.
- Шкала статусов КЭДО 0–3 — допущение исполнителя до согласования с заказчиком.
- Численность групп взята из источников с разными периметрами и датами и не суммируется; фактическое число
  сотрудников на КЭДО не измерено.
- Контроль над юрлицами (холдинговые периметры) не подтверждён платными источниками.
- Трудозатраты полного объёма — сценарии на допущениях, а не хронометраж.

## Материалы этапа 1

- [Отчёт по этапу 1 (Word)](https://drive.google.com/file/d/13jVzI93RZJj52gajzGayOUs-LvwE8upH/view)
- [Google-таблица пилотного реестра](https://docs.google.com/spreadsheets/d/1j76joAUl9uM53ZG3seMnnp1WTsCfgjXRVmJJNqeig-Q/edit)
- [Дашборд Yandex DataLens](https://datalens.yandex/cu1kv4i9oubwu)

## English summary

Stage 1 of a data-analytics case for WEI Group (Netology): building a registry of Russian employers with
2,000+ staff and estimating adoption of electronic HR document workflows (KEDO). The project compares data
sources and automation options on a pilot: a 590-entity registry built from Federal Tax Service open data and
DaData, 29 dated, source-linked adoption signals (11 of 18 target groups show adoption, 61.1 %, 95 % CI 39–80 %,
not a market estimate), a comparison of four search methods and a 39–391 person-day plan for the full scope.
The pipeline is reproducible offline (71 tests; an audit re-runs 10 stages and checks 29 outputs by SHA-256),
and results are published in a Yandex DataLens dashboard and a Colab notebook.

---

Автор — Анастасия Калугина ([nastkalugi3](https://github.com/nastkalugi3)). Код распространяется по лицензии MIT;
данные — на условиях исходных источников.
