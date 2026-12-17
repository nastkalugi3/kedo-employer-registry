"""Генератор ноутбука «Расчёты этапа 1 в коде» для кейса WEI Group / КЭДО.

Ноутбук пересчитывает из архива «03 Код и данные.zip» показатели, которые
показаны в Google-таблице «02 Пилотный реестр работодателей и КЭДО» и в
дашборде DataLens, и сверяет их с опубликованной таблицей.

Запуск: python make_calc_notebook.py OUT.ipynb
"""

from __future__ import annotations

import sys

import nbformat as nbf

ARCHIVE_ID = '1LikyMZYbjN6N0oHqHr686Kuk82WwISQF'
ARCHIVE_SHA256 = '03beb6e41615d9baf213f4eebcfe2d74669512689cb6242ed9e9d4099c8858f9'
SHEET_ID = '1j76joAUl9uM53ZG3seMnnp1WTsCfgjXRVmJJNqeig-Q'
FOLDER_URL = 'https://drive.google.com/drive/folders/13eLChZk41TqHybD-Dvb2IpSJVmVyVaWk'
DASH_URL = 'https://datalens.yandex/cu1kv4i9oubwu'

cells: list = []


def md(text: str) -> None:
    """Добавить markdown-ячейку."""
    cells.append(nbf.v4.new_markdown_cell(text.strip('\n')))


def code(text: str) -> None:
    """Добавить ячейку с кодом."""
    cells.append(nbf.v4.new_code_cell(text.strip('\n')))


# ---------------------------------------------------------------------------
md(f"""
# WEI Group — реестр работодателей и КЭДО: расчёты этапа 1 в коде

**Что делает ноутбук.** Пересчитывает из исходных данных проекта ключевые показатели, которые показаны в
[Google-таблице «02 Пилотный реестр работодателей и КЭДО»](https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit)
и в [дашборде DataLens]({DASH_URL}), и автоматически сверяет результат с опубликованной таблицей.

**Как запустить.** «Среда выполнения» → «Выполнить все» (Ctrl+F9). Занимает около минуты. Ключи API и вход
в Google не нужны: ноутбук сам скачивает архив «03 Код и данные.zip» из [папки этапа 1]({FOLDER_URL}),
проверяет его контрольную сумму и ничего не записывает в Google Sheets.

**Ожидаемый результат.** Все сверки в разделе 10 — «совпадает»; полный конвейер в разделе 11 воспроизводит
29 сохранённых результатов без изменений.

| Лист Google-таблицы | Пункт ТЗ | Раздел ноутбука |
|---|---|---|
| «Юрлица v3», «Реестр v3.3 — 590 ИНН», «DaData — итоги 590» | 1.1 — юрлица, численность, отрасль, регион | 4 |
| «Группы v3», «Сводка v3» | 2.1 — отбор и сегментация | 5 |
| «Свидетельства v3», «v3.6 — КЭДО» | 3.1 — признаки и бренды КЭДО | 6 |
| «v3.7 — журнал поиска», «v3.7 — сравнение» | подход: сравнение способов поиска | 7 |
| «v3.7 — бюджет» | подход: трудозатраты, сроки, платные ресурсы | 8 |
| DL39_* (данные дашборда) | 4.1 — дашборд | 9 |

Пилот — исследовательская выборка, а не оценка рынка: доли ниже нельзя переносить на всех работодателей РФ.
""")

# ---------------------------------------------------------------------------
md("""
## 1. Подготовка

**Цель:** подключить библиотеки, зафиксировать версии и параметры, задать единое оформление таблиц и графиков.
**Результат:** версии библиотек выведены; функции форматирования готовы.
""")

code(f"""
import hashlib
import io
import json
import math
import random
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, MaxNLocator
import pandas as pd
from IPython.display import Markdown, display

# Воспроизводимость: случайных операций в расчётах нет, seed задан на случай доработки.
SEED = 2026
random.seed(SEED)
np.random.seed(SEED)

# Откуда берём данные. Архив и таблица лежат в папке этапа 1 и открыты по ссылке.
ARCHIVE_ID = '{ARCHIVE_ID}'
ARCHIVE_SHA256 = '{ARCHIVE_SHA256}'  # версия комплекта от 15.12.2026
SHEET_ID = '{SHEET_ID}'
WORK_DIR = Path('wei_kedo_release')

print(f'Python {{sys.version.split()[0]}}; pandas {{pd.__version__}}; numpy {{np.__version__}}; '
      f'matplotlib {{matplotlib.__version__}}')
""")

code("""
# --- Оформление чисел: пробел между разрядами, запятая в дробях (как в отчёте) ---
NBSP = '\\u00a0'


def is_missing(x) -> bool:
    \"\"\"Пустое значение: None, NaN или пустая строка.\"\"\"
    return x is None or x == '' or (isinstance(x, float) and math.isnan(x))


def fmt_int(x) -> str:
    \"\"\"Целое с разделителем разрядов: 2577160 → «2 577 160».\"\"\"
    return '—' if is_missing(x) else f'{int(round(float(x))):,}'.replace(',', NBSP)


def fmt_num(x, digits: int = 1) -> str:
    \"\"\"Дробное с запятой: 22.44 → «22,4».\"\"\"
    if is_missing(x):
        return '—'
    return f'{float(x):,.{digits}f}'.replace(',', ' ').replace('.', ',').replace(' ', NBSP)


def fmt_pct(x, digits: int = 1) -> str:
    \"\"\"Доля 0–1 в процентах: 0.6111 → «61,1 %».\"\"\"
    return '—' if is_missing(x) else fmt_num(100 * x, digits) + NBSP + '%'


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    \"\"\"95-процентный интервал Уилсона для доли k/n.

    Выбран вместо нормального приближения: на выборке из 18–19 групп он не выходит за 0–100 %.
    \"\"\"
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


# --- Таблицы: подпись «Таблица N — …» и источник под таблицей (ГОСТ 7.32) ---
TABLE_NO = 0


def show(df: pd.DataFrame, caption: str, source: str | None = None, right: list[str] | None = None) -> None:
    \"\"\"Показать таблицу без индекса, с нумерованной подписью и источником.\"\"\"
    global TABLE_NO
    TABLE_NO += 1
    sty = (df.style.hide(axis='index').set_properties(**{'text-align': 'left'})
           .set_caption(f'Таблица {TABLE_NO} — {caption}')
           .set_table_styles([
               {'selector': 'caption', 'props': 'caption-side: top; text-align: left; font-weight: 600; '
                                                 'font-size: 13px; padding: 4px 0 6px 0;'},
               {'selector': 'th', 'props': 'text-align: left; background: #f3f5f8; font-weight: 600; '
                                            'padding: 4px 10px; border-bottom: 1px solid #c9ced6;'},
               {'selector': 'td', 'props': 'padding: 3px 10px; border-bottom: 1px solid #eceff3;'},
           ]))
    if right:
        sty = sty.set_properties(subset=right, **{'text-align': 'right'})
    display(sty)
    if source:
        display(Markdown(f'<small>Источник: {source}</small>'))


# --- Графики: один акцентный цвет, остальное нейтральное; заголовок — вывод, а не тема ---
ACCENT, MUTED, INK = '#1f5c99', '#c4cad2', '#2b2f33'
plt.rcParams.update({
    'figure.dpi': 110, 'font.size': 10, 'axes.titlesize': 12, 'axes.titleweight': 'bold',
    'axes.titlelocation': 'left', 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.edgecolor': '#9aa1a9', 'axes.labelcolor': INK, 'xtick.color': INK, 'ytick.color': INK,
    'axes.grid': True, 'grid.color': '#e6e9ed', 'grid.linewidth': 0.8, 'axes.axisbelow': True,
})
FIG_NO = 0


def finish(fig, ax, title: str, caption: str, source: str) -> None:
    \"\"\"Заголовок-вывод сверху, подпись «Рисунок N — …» и источник снизу.\"\"\"
    global FIG_NO
    FIG_NO += 1
    ax.set_title(title, pad=12)
    # Подписи ставим в пунктах ниже оси X: так они не наезжают на подпись оси при любой высоте рисунка.
    where = {'xy': (0.01, 0), 'xycoords': ('figure fraction', 'axes fraction'), 'textcoords': 'offset points',
             'ha': 'left', 'va': 'top', 'annotation_clip': False}
    ax.annotate(f'Рисунок {FIG_NO} — {caption}', xytext=(0, -46), fontsize=10, color=INK, **where)
    ax.annotate(f'Источник: {source}', xytext=(0, -62), fontsize=8.5, color='#6b7178', **where)
    plt.show()


def hbar(labels, values, highlight, title, caption, source, xlabel, value_fmt=fmt_int):
    \"\"\"Горизонтальные столбцы: акцентом выделены значения, важные для вывода.\"\"\"
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(labels) + 1.2))
    colors = [ACCENT if h else MUTED for h in highlight]
    y = np.arange(len(labels))[::-1]
    ax.barh(y, values, color=colors, height=0.62)
    ax.set_yticks(y, labels)
    ax.grid(axis='y', visible=False)
    ax.set_xlabel(xlabel)
    for yi, v in zip(y, values):
        ax.text(v, yi, NBSP + value_fmt(v), va='center', fontsize=9, color=INK)
    ax.set_xlim(0, max(values) * 1.15)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_int(v)))
    finish(fig, ax, title, caption, source)
""")

# ---------------------------------------------------------------------------
md("""
## 2. Загрузка данных

**Цель:** получить архив «03 Код и данные.zip» той же версии, что лежит в комплекте, и распаковать его.
**Как проверяем подлинность:** сравниваем SHA-256 скачанного архива с контрольной суммой комплекта.
Если рядом с ноутбуком уже лежит архив (например, при запуске на своём компьютере), используется он.
**Результат:** таблица слоёв данных с числом строк.
""")

code("""
def get_archive() -> Path:
    \"\"\"Вернуть путь к архиву: локальная копия или загрузка из Google Drive по публичной ссылке.\"\"\"
    for name in ('03 Код и данные.zip', '03_code_and_data.zip'):
        if Path(name).is_file():
            print(f'Использую локальный архив: {name}')
            return Path(name)
    url = f'https://drive.usercontent.google.com/download?id={ARCHIVE_ID}&export=download&confirm=t'
    target = Path('03_code_and_data.zip')
    with urllib.request.urlopen(url, timeout=120) as resp:
        target.write_bytes(resp.read())
    if not target.read_bytes()[:2] == b'PK':
        raise RuntimeError('Google Drive вернул не архив: проверьте, что файл открыт по ссылке.')
    print(f'Архив скачан из Google Drive: {target.stat().st_size / 1024:.0f} КБ')
    return target


archive = get_archive()
sha = hashlib.sha256(archive.read_bytes()).hexdigest()
if sha == ARCHIVE_SHA256:
    print('Контрольная сумма совпадает с комплектом 15.12.2026')
else:
    print(f'ВНИМАНИЕ: SHA-256 {sha[:16]}… отличается от комплекта — архив мог быть обновлён.')

with zipfile.ZipFile(archive) as z:
    z.extractall(WORK_DIR)
ROOT = WORK_DIR / 'wei_kedo'
DATA = ROOT / 'data'


def read(rel: str) -> pd.DataFrame:
    \"\"\"Прочитать CSV слоя данных: все поля как текст, пустые — пустые строки (ИНН не теряют нули).\"\"\"
    return pd.read_csv(DATA / rel, dtype=str, keep_default_na=False, encoding='utf-8-sig')


LAYERS = {
    'Юрлица пилота до очистки': 'out/legal_entities.csv',
    'Группы v3': 'review_v3/units_v3.csv',
    'Юрлица v3': 'review_v3/legal_v3.csv',
    'Свидетельства v3': 'review_v3/evidence_v3.csv',
    'Реестр v3.3 — 590 ИНН': 'enrichment_v33/registry_v33.csv',
    'v3.6 — КЭДО': 'perimeter_v36/kedo_sources.csv',
    'v3.7 — журнал поиска': 'pilot_v37/search_log.csv',
    'v3.7 — бюджет': 'pilot_v37/budget_v37.csv',
}
T = {name: read(rel) for name, rel in LAYERS.items()}
show(pd.DataFrame({'Слой данных (лист таблицы)': list(LAYERS),
                   'Файл в архиве': [f'data/{r}' for r in LAYERS.values()],
                   'Строк': [fmt_int(len(T[n])) for n in LAYERS]}),
     'Слои данных, которые использует ноутбук', 'архив «03 Код и данные.zip», снимок 13.12.2026',
     right=['Строк'])
""")

# ---------------------------------------------------------------------------
md("""
## 3. Проверка данных

**Цель:** до расчётов убедиться, что ключи уникальны, ИНН проходят контрольную сумму, ссылки между таблицами
не теряются, а в ключевых полях нет пропусков.
**Ожидаемый результат:** все проверки — «да»; иначе ячейка остановится с ошибкой.
""")

code("""
def inn_ok(inn: str) -> bool:
    \"\"\"Контрольная сумма 10-значного ИНН юрлица (алгоритм ФНС).\"\"\"
    if len(inn) != 10 or not inn.isdigit():
        return False
    weights = (2, 4, 10, 3, 5, 9, 4, 6, 8)
    return sum(int(d) * w for d, w in zip(inn, weights)) % 11 % 10 == int(inn[-1])


units, legal, evidence, registry = T['Группы v3'], T['Юрлица v3'], T['Свидетельства v3'], T['Реестр v3.3 — 590 ИНН']
checks = [
    ('Группы v3', 'ID группы уникален', units.unit_id.is_unique),
    ('Юрлица v3', 'ИНН уникален', legal.inn.is_unique),
    ('Юрлица v3', 'все ИНН проходят контрольную сумму', legal.inn.map(inn_ok).all()),
    ('Юрлица v3', 'каждое юрлицо относится к группе из «Группы v3»', legal.unit_id.isin(units.unit_id).all()),
    ('Свидетельства v3', 'ID свидетельства уникален', evidence.ev_id.is_unique),
    ('Свидетельства v3', 'каждое свидетельство относится к группе', evidence.unit_id.isin(units.unit_id).all()),
    ('Свидетельства v3', 'у каждого есть ссылка на источник', (evidence.url != '').all()),
    ('Реестр 590 ИНН', 'ИНН уникален', registry.inn.is_unique),
    ('Реестр 590 ИНН', 'все ИНН проходят контрольную сумму', registry.inn.map(inn_ok).all()),
    ('Реестр 590 ИНН', 'юрлица пилота v3 входят в реестр', legal.inn.isin(registry.inn).all()),
    ('Реестр 590 ИНН', 'нет полных дублей строк', not registry.duplicated().any()),
]
table = pd.DataFrame(checks, columns=['Таблица', 'Проверка', 'Пройдена'])
table['Пройдена'] = table['Пройдена'].map({True: 'да', False: 'НЕТ'})
show(table, 'Проверки целостности данных', 'расчёт по архиву')
assert (table['Пройдена'] == 'да').all(), 'Есть непройденные проверки — смотрите таблицу выше'
""")

# ---------------------------------------------------------------------------
md("""
## 4. Пункт 1.1 ТЗ — юрлица: численность, отрасль, регион

**Цель:** повторить расчёты листов «Юрлица v3» (пилот: 26 групп и их юрлица) и «Реестр v3.3 — 590 ИНН»
(расширенный реестр, обогащённый через DaData и данные ФНС).
**Ожидаемый результат:** 321 → 314 юрлиц пилота после удаления ошибок сопоставления; в реестре 590 ИНН,
из них 469 действующих; у всех действующих есть ОКВЭД.
""")

code("""
raw = T['Юрлица пилота до очистки']
n_raw, n_err = len(raw), int(raw.match_check.str.contains('ошибка').sum())
n_legal = len(legal)
fill = {
    'ОКВЭД': (legal.okved != '').sum(),
    'Регион': (legal.region != '').sum(),
    'СЧР (любой год)': (legal.schr != '').sum(),
    'СЧР за 2025 год': ((legal.schr != '') & (legal.schr_year == '2025')).sum(),
}
pilot = {'legal_raw': n_raw, 'legal_clean': n_legal, **{k: int(v) for k, v in fill.items()}}

names = ['Юрлиц в исходном реестре пилота', 'Ошибки сопоставления по названию',
         'Юрлиц после очистки (уникальные ИНН)'] + [f'Заполнено: {k}' for k in fill]
values = [fmt_int(n_raw), fmt_int(n_err), fmt_int(n_legal)]
values += [f'{fmt_int(v)} из {n_legal} ({fmt_pct(v / n_legal)})' for v in fill.values()]
show(pd.DataFrame({'Показатель': names, 'Значение': values}), 'Юрлица пилота: очистка и полнота полей',
     'листы «Юрлица v3», «Сводка v3»; архив data/review_v3', right=['Значение'])
""")

code("""
# Реестр v3.3: 314 ИНН пилота + 276 новых кандидатов из выгрузки ФНС, обогащённых через DaData.
status_ru = {'ACTIVE': 'действует', 'LIQUIDATED': 'ликвидировано', 'BANKRUPT': 'банкротство',
             'REORGANIZING': 'реорганизация', 'UNKNOWN': 'не сопоставлено однозначно'}
scope_ru = {'pilot': 'Пилот (314)', 'candidate': 'Новые (276)'}
by_status = (pd.crosstab(registry.api_legal_status, registry.scope)
             .reindex(index=list(status_ru), columns=['pilot', 'candidate']).fillna(0).astype(int))
by_status['Всего'] = by_status.sum(axis=1)

reg = {
    'total': len(registry),
    'active': int((registry.api_legal_status == 'ACTIVE').sum()),
    'matched': int((registry.api_match == 'matched').sum()),
    'okved_api': int((registry.api_okved != '').sum()),
    'okved_combined': int((registry.okved_combined != '').sum()),
    'okved_active': int(((registry.api_legal_status == 'ACTIVE') & (registry.api_okved != '')).sum()),
    'schr_2025': int((registry.fns_schr_2025 != '').sum()),
}
out = by_status.rename(index=status_ru).reset_index()
out.columns = ['Юридический статус', 'Пилот (314)', 'Новые (276)', 'Всего (590)']
for c in out.columns[1:]:
    out[c] = out[c].map(fmt_int)
show(out, 'Юридический статус 590 ИНН реестра v3.3', 'лист «DaData — итоги 590»; DaData findById/party, 2026',
     right=list(out.columns[1:]))

show(pd.DataFrame({
    'Показатель': ['Однозначно сопоставлено с DaData', 'ОКВЭД от DaData', 'ОКВЭД с учётом данных пилота',
                   'ОКВЭД у действующих', 'СЧР ФНС за 2025 год'],
    'Значение': [f"{fmt_int(reg['matched'])} из 590 ({fmt_pct(reg['matched'] / 590, 2)})",
                 f"{fmt_int(reg['okved_api'])} ({fmt_pct(reg['okved_api'] / 590, 2)})",
                 f"{fmt_int(reg['okved_combined'])} ({fmt_pct(reg['okved_combined'] / 590)})",
                 f"{fmt_int(reg['okved_active'])} из {fmt_int(reg['active'])} (100 %)"
                 if reg['okved_active'] == reg['active'] else fmt_int(reg['okved_active']),
                 f"{fmt_int(reg['schr_2025'])} из 590"],
}), 'Полнота полей реестра v3.3', 'лист «DaData — итоги 590»', right=['Значение'])

hbar(list(out['Юридический статус']), by_status['Всего'].tolist(), [s == 'ACTIVE' for s in by_status.index],
     f"{fmt_int(reg['active'])} из 590 ИНН — действующие юрлица",
     'Юридический статус юрлиц реестра v3.3', 'DaData, лист «Реестр v3.3 — 590 ИНН»', 'Число юрлиц')
""")

# ---------------------------------------------------------------------------
md("""
## 5. Пункт 2.1 ТЗ — отбор и сегментация групп

**Цель:** повторить отбор кандидатов от 2 000 сотрудников и сегментацию ME / L / LE на листе «Группы v3».
**Важно:** численность групп взята из разных источников и периметров (отчёты, кейсы, нижние границы), поэтому
её не суммируют; суммы ниже приведены только для сверки с листом «Сводка v3».
**Ожидаемый результат:** из 26 объектов пилота 18 кандидатов; 16 из них по оценке LE.
""")

code("""
units['hc'] = pd.to_numeric(units.hc_final, errors='coerce')
cand = units[units.target_v3 == 'кандидат ≥2 000'].copy()
legacy = units[units.in_target == 'да'].copy()  # контрольная когорта редакции 2 (19 объектов)

target_counts = units.target_v3.value_counts()
show(target_counts.rename_axis('Решение об отборе').reset_index(name='Объектов').assign(
        Объектов=lambda d: d['Объектов'].map(fmt_int)),
     f'Отбор {len(units)} объектов пилота по порогу 2 000 сотрудников', 'лист «Группы v3»', right=['Объектов'])

seg = cand.segment_v3.value_counts()
groups = {
    'units': len(units), 'candidates': len(cand),
    'outdated': int((units.target_v3 == 'устаревшая оценка').sum()),
    'hc_candidates_ref': int(cand.hc.sum()), 'revenue_known': int((cand.revenue_bln != '').sum()),
    'segment_LE': int(seg.get('LE', 0)),
}
show(pd.DataFrame({'Сегмент кандидата': seg.index, 'Групп': seg.values.astype(int)}).assign(
        Групп=lambda d: d['Групп'].map(fmt_int)),
     'Сегменты 18 кандидатов (ME 2 000–4 999, L 5 000–9 999, LE ≥10 000)', 'лист «Группы v3»', right=['Групп'])

view = cand.sort_values('hc', ascending=False)[['name', 'type', 'industry', 'hc', 'hc_type_v3', 'segment_v3',
                                                 'revenue_bln', 'kedo_status_v3']].copy()
view['hc'] = view.hc.map(fmt_int)
view['revenue_bln'] = view.revenue_bln.map(lambda v: fmt_num(v) if v else '—')
view.columns = ['Группа', 'Тип', 'Отрасль', 'Оценка численности, чел.', 'Тип оценки', 'Сегмент',
                'Выручка, млрд ₽', 'Статус КЭДО']
show(view, '18 кандидатов от 2 000 сотрудников', 'лист «Группы v3»; источники численности — в таблице',
     right=['Оценка численности, чел.', 'Выручка, млрд ₽'])
print(f"Справочно (не для выводов): сумма исходных оценок 18 кандидатов — {fmt_int(groups['hc_candidates_ref'])} чел.; "
      f"выручка известна у {groups['revenue_known']} из {len(cand)}.")

top = cand.sort_values('hc', ascending=False)
hbar(top.name.tolist(), top.hc.tolist(), (top.hc >= 10_000).tolist(),
     f"{groups['segment_LE']} из {len(cand)} кандидатов — по оценке LE (от 10 000 сотрудников)",
     'Оценка численности 18 кандидатов (периметры разные, не суммировать)',
     'лист «Группы v3»: отчёты групп, кейсы вендоров, СЧР ФНС', 'Сотрудников, чел.')
""")

# ---------------------------------------------------------------------------
md("""
## 6. Пункт 3.1 ТЗ — признаки КЭДО и бренды

**Цель:** повторить статусы КЭДО кандидатов (шкала 0–3 — допущение исполнителя до получения КП заказчика),
долю групп со статусом 2–3 с доверительным интервалом и разбор свидетельств.
**Ожидаемый результат:** у 11 из 18 кандидатов статус 2–3 (61,1 %, 95 % ДИ 39–80 %); 29 свидетельств,
из них 23 датированы.
""")

code("""
labels = {'0': '0 — данных не найдено', '1': '1 — интерес / выбор', '2': '2 — внедрение / частично',
          '3': '3 — масштабно'}


def cohort(df: pd.DataFrame) -> dict:
    \"\"\"Статусы и доля 2–3 в когорте групп.\"\"\"
    st = df.kedo_status_v3.astype(int)
    k, n = int((st >= 2).sum()), len(df)
    active = df[st >= 2]
    return {'n': n, 'k': k, 'share': k / n, 'ci': wilson(k, n), 'counts': st.value_counts().to_dict(),
            'hc_ref': int(df.hc.sum()), 'hc_23': int(active.hc.sum()), 'hc_3': int(df[st == 3].hc.sum())}


kedo = cohort(cand)
kedo_v2 = cohort(legacy)
rows = []
for name, c in [('Кандидаты v3 (основная когорта)', kedo), ('Контрольная когорта редакции 2', kedo_v2)]:
    rows.append([name, fmt_int(c['n']), fmt_int(c['k']), fmt_pct(c['share']),
                 f"{fmt_pct(c['ci'][0], 0)} – {fmt_pct(c['ci'][1], 0)}"])
show(pd.DataFrame(rows, columns=['Когорта', 'Групп', 'Со статусом 2–3', 'Доля', '95 % ДИ Уилсона']),
     'Доля групп с признаками КЭДО уровня 2–3', 'листы «Сводка v3», «Свидетельства v3»',
     right=['Групп', 'Со статусом 2–3', 'Доля'])

counts = [kedo['counts'].get(s, 0) for s in (0, 1, 2, 3)]
hbar([labels[str(s)] for s in (0, 1, 2, 3)], counts, [s >= 2 for s in (0, 1, 2, 3)],
     f"У {kedo['k']} из {kedo['n']} кандидатов найдены признаки КЭДО уровня 2–3 ({fmt_pct(kedo['share'])})",
     'Статус КЭДО 18 кандидатов (статус 0 — данных не найдено, а не отсутствие КЭДО)',
     'лист «Свидетельства v3»: кейсы вендоров, СМИ, вакансии', 'Групп')
""")

code("""
ev = evidence.copy()
ev['st'] = ev.status_reviewed.astype(int)
ev_stats = {'total': len(ev), 'dated': int((ev.date_quality != 'без даты').sum()),
            'legal_linked': int((ev.legal_inn_candidate != '').sum())}
src = ev.source_type.value_counts()
show(pd.DataFrame({'Тип источника': src.index, 'Свидетельств': src.values}).assign(
        Свидетельств=lambda d: d['Свидетельств'].map(fmt_int)),
     f"Источники {ev_stats['total']} свидетельств КЭДО ({ev_stats['dated']} датированы, "
     f"{ev_stats['legal_linked']} привязаны к ИНН юрлица)", 'лист «Свидетельства v3»', right=['Свидетельств'])

# Бренд считаем по группе один раз, только по свидетельствам уровня 2–3 и только у кандидатов —
# так же, как диаграмма брендов в дашборде.
br = ev[ev.unit_id.isin(cand.unit_id) & (ev.st >= 2) & ~ev.brand.isin(['', 'не установлен', '—'])]
brands = br.groupby('brand').unit_id.nunique().sort_values(ascending=False)
hbar(brands.index.tolist(), brands.values.tolist(), [v == brands.max() for v in brands.values],
     f'Чаще всего встречается {brands.index[0]} — у {brands.iloc[0]} групп',
     'Бренды КЭДО у кандидатов со статусом 2–3 (группа считается один раз на бренд)',
     'лист «Свидетельства v3»', 'Групп')

new = T['v3.6 — КЭДО']
dec_ru = {'accept_scope': 'принято в периметре источника', 'corroboration': 'подтверждает известное',
          'candidate_only': 'только кандидат, нужна проверка', 'reject': 'отклонено'}
dec = new.decision.value_counts().rename(index=dec_ru)
show(pd.DataFrame({'Решение': dec.index, 'Сигналов': dec.values}).assign(Сигналов=lambda d: d['Сигналов'].map(fmt_int)),
     f'Новые сигналы поиска v3.6: {len(new)} шт. (в показатель 11 из 18 не входят)', 'лист «v3.6 — КЭДО»',
     right=['Сигналов'])
""")

# ---------------------------------------------------------------------------
md("""
## 7. Сравнение способов поиска КЭДО (v3.7)

**Цель:** пересчитать итоги сравнительного пилота из журнала 32 поисковых запросов: 8 юрлиц × 4 способа.
**Ожидаемый результат:** совпадение со сводкой «v3.7 — сравнение». Точность и полнота не считаются —
нет независимой эталонной разметки.
""")

code("""
log = T['v3.7 — журнал поиска']
method_ru = {'general': 'Общий поиск', 'official': 'Официальный сайт', 'vendor_industry': 'Вендоры / отраслевые СМИ',
             'vacancies': 'Вакансии'}
outcome_ru = {'scope_case': 'Кейс на уровне бренда', 'scope_lead': 'Сигнал на уровне бренда', 'rejected': 'Отклонено',
              'no_relevant_result': 'Нет пригодного результата', 'domain_unverified': 'Домен не установлен'}
cmp37 = pd.crosstab(log.method, log.outcome).reindex(index=list(method_ru), columns=list(outcome_ru), fill_value=0)
cmp37.insert(0, 'queries', log.method.value_counts())
cmp37_out = cmp37.rename(index=method_ru, columns={'queries': 'Запросов', **outcome_ru}).reset_index(names='Способ')
show(cmp37_out, 'Результаты 32 запросов по способам поиска', 'лист «v3.7 — журнал поиска»',
     right=list(cmp37_out.columns[1:]))
""")

# ---------------------------------------------------------------------------
md("""
## 8. Трудозатраты, сроки и платные ресурсы полного объёма

**Цель:** пересчитать сценарии листа «v3.7 — бюджет» по формуле
*часы = настройка + сопровождение + группы × минуты на группу + ручная проверка юрлиц + выборочная QA + отчётность*.
Допущения вынесены в таблицу `ASSUMPTIONS` — их можно поменять и перезапустить ячейку.
**Важно:** это сценарии, а не измеренное время людей. Стоимость поиска и труда зависит от тарифа и ставки,
которые не согласованы, поэтому в рублях показан только публичный тариф DaData.
**Ожидаемый результат:** 309,5 / 897,75 / 3 127,33 активного часа = 39 / 113 / 391 человеко-день.
""")

code("""
# Допущения сценариев (как в scripts/kedo_pilot_v37.py): группы, юрлица, мин на группу, доля ручной проверки юрлиц,
# мин на юрлицо, настройка ч, сопровождение ч, доп. групп на QA, отчётность ч.
ASSUMPTIONS = pd.DataFrame(
    [('Оптимистичный', 1500, 15000, 6, 0.05, 3, 24, 24, 100, 24),
     ('Базовый', 2250, 27500, 10, 0.15, 5, 32, 40, 150, 32),
     ('Рисковый', 3000, 40000, 15, 0.40, 8, 40, 64, 200, 40)],
    columns=['scenario', 'groups', 'legal', 'min_per_group', 'legal_share', 'min_per_legal',
             'setup_h', 'supervision_h', 'qa_extra', 'report_h'])
QA_MIN_PER_GROUP = 12            # минут на независимую проверку одной группы
QA_SHARE = 0.10                  # доля групп в выборочной QA
DADATA_RUB_YEAR = 56_000         # DaData «Максимальный», публичный тариф dadata.ru/pricing (не куплен)


def budget(a: pd.DataFrame) -> pd.DataFrame:
    \"\"\"Активные часы, человеко-дни (8 ч, вверх) и недели (40 ч) по сценариям.\"\"\"
    b = a.copy()
    b['search_h'] = b.groups * b.min_per_group / 60
    b['legal_n'] = np.ceil(b.legal * b.legal_share).astype(int)
    b['legal_h'] = b.legal_n * b.min_per_legal / 60
    b['qa_n'] = np.ceil(b.groups * QA_SHARE).astype(int) + b.qa_extra
    b['qa_h'] = b.qa_n * QA_MIN_PER_GROUP / 60
    b['hours'] = b.setup_h + b.supervision_h + b.search_h + b.legal_h + b.qa_h + b.report_h
    b['days'] = np.ceil(b.hours / 8).astype(int)
    b['weeks'] = b.hours / 40
    return b


bud = budget(ASSUMPTIONS)
rows = {
    'Групп / юрлиц (допущение)': [f'{fmt_int(g)} / {fmt_int(n)}' for g, n in zip(bud.groups, bud.legal)],
    'Поиск и проверка КЭДО, ч': [fmt_num(v, 2) for v in bud.search_h],
    'Ручная проверка юрлиц, ч': [fmt_num(v, 2) for v in bud.legal_h],
    'Выборочная QA групп, ч': [fmt_num(v, 2) for v in bud.qa_h],
    'Настройка + сопровождение + отчёт, ч': [fmt_int(v) for v in bud.setup_h + bud.supervision_h + bud.report_h],
    'Всего активных часов': [fmt_num(v, 2) for v in bud.hours],
    'Человеко-дней (8 ч, вверх)': [fmt_int(v) for v in bud.days],
    'Недель одного аналитика (40 ч)': [fmt_num(v, 2) for v in bud.weeks],
    'DaData «Максимальный», ₽/год': [fmt_int(DADATA_RUB_YEAR)] * 3,
}
out = pd.DataFrame(rows, index=list(bud.scenario)).T.reset_index(names='Показатель')
show(out, 'Сценарии трудозатрат и сроков полного объёма', 'лист «v3.7 — бюджет»; тариф — dadata.ru/pricing',
     right=list(bud.scenario))

fig, ax = plt.subplots(figsize=(9, 2.6))
y = np.arange(3)[::-1]
ax.barh(y, bud.hours, color=[MUTED, ACCENT, MUTED], height=0.6)
ax.set_yticks(y, bud.scenario)
ax.grid(axis='y', visible=False)
ax.set_xlabel('Активных часов')
for yi, h, d in zip(y, bud.hours, bud.days):
    ax.text(h, yi, f'{NBSP}{fmt_num(h, 0)} ч ≈ {d} чел.-дн.', va='center', fontsize=9)
ax.set_xlim(0, bud.hours.max() * 1.3)
ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_int(v)))
base = bud.set_index('scenario').loc['Базовый']
finish(fig, ax, f"Базовый сценарий — {fmt_num(base.hours, 0)} активных часов, или {int(base.days)} человеко-дней",
       'Сценарии трудозатрат полного объёма (не измеренное время)', 'лист «v3.7 — бюджет»')
""")

# ---------------------------------------------------------------------------
md("""
## 9. Данные дашборда DataLens (пункт 4.1 ТЗ)

**Цель:** собрать шесть витрин DL39_* тем же скриптом, которым собран опубликованный дашборд, и вывести
контрольные значения. Сравнение витрин с листами таблицы по каждой ячейке — в разделе 10.
**Ожидаемый результат:** 26 групп, 18 целевых, 11 со статусом 2–3; 590 ИНН, 469 действующих, СЧР 2025 у 379.
""")

code("""
sys.path.insert(0, str(ROOT / 'datalens_v39'))
from build_datalens import build  # noqa: E402  — скрипт из архива, сетевых запросов не делает

DL_DIR = Path('dl39')
qa = build(archive, DL_DIR)
DL = {p.stem: pd.read_csv(p, dtype=str, keep_default_na=False, encoding='utf-8-sig')
      for p in sorted(DL_DIR.glob('DL39_*.csv'))}
qa_ru = {'group_rows': 'Групп в витрине', 'target_groups': 'Целевых групп',
         'target_status_ge2': 'Целевых со статусом 2–3', 'target_revenue_known': 'Целевых с выручкой',
         'legal_rows': 'Юрлиц (ИНН)', 'legal_active': 'Действующих юрлиц', 'active_okved_known': 'Действующих с ОКВЭД',
         'schr_2025_known': 'Юрлиц с СЧР 2025', 'evidence_v3': 'Исторических свидетельств',
         'evidence_new': 'Новых сигналов v3.6'}
show(pd.DataFrame({'Контрольное значение': list(qa_ru.values()), 'Значение': [fmt_int(qa[k]) for k in qa_ru]}),
     'Контрольные значения витрин дашборда', 'витрины DL39_*, дашборд {DASH_URL}',
     right=['Значение'])
show(pd.DataFrame({'Витрина': list(DL), 'Строк': [fmt_int(len(d)) for d in DL.values()],
                   'Столбцов': [fmt_int(d.shape[1]) for d in DL.values()]}),
     'Витрины DL39_*', 'datalens_v39/build_datalens.py', right=['Строк', 'Столбцов'])
""".replace('{DASH_URL}', DASH_URL))

# ---------------------------------------------------------------------------
md(f"""
## 10. Сверка с Google-таблицей

**Цель:** убедиться, что расчёт в коде даёт те же значения, что опубликованы в
[таблице «02 Пилотный реестр работодателей и КЭДО»](https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit).
Листы читаются по открытой ссылке в формате CSV, без входа в Google.
**Что сравниваем:** «Сводка v3», «DaData — итоги 590», «v3.7 — сравнение», «v3.7 — бюджет» — по показателям;
шесть листов DL39_* — по каждой ячейке.
**Ожидаемый результат:** во всех строках итоговой таблицы — «совпадает».
""")

code("""
GIDS = {'Сводка v3': 83001, 'DaData — итоги 590': 83402, 'v3.7 — сравнение': 83803, 'v3.7 — бюджет': 83804,
        'DL39_groups': 83901, 'DL39_group_brands': 83902, 'DL39_legal': 83903, 'DL39_evidence_v3': 83904,
        'DL39_evidence_new': 83905, 'DL39_search_log': 83906}


def sheet(name: str) -> pd.DataFrame | None:
    \"\"\"Лист опубликованной таблицы как DataFrame (все поля — текст); None, если сеть недоступна.

    Для запуска без интернета можно положить выгрузки листов в папку sheet_cache/<gid>.csv.
    \"\"\"
    cached = Path('sheet_cache') / f'{GIDS[name]}.csv'
    if cached.is_file():
        return pd.read_csv(cached, dtype=str, keep_default_na=False)
    url = f'https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={GIDS[name]}'
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            text = resp.read().decode('utf-8')
    except Exception as exc:  # нет сети или доступа — сверку пропускаем, расчёты выше остаются в силе
        print(f'Лист «{name}» не загружен: {exc}')
        return None
    return pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)


def num(x) -> float | None:
    \"\"\"Число из ячейки таблицы: «61,1%» → 61.1; «2 577 160» → 2577160; текст → None.\"\"\"
    s = str(x).replace(NBSP, '').replace('\\u202f', '').replace(' ', '').replace('%', '').replace(',', '.')
    try:
        return float(s)
    except ValueError:
        return None


def same(a, b, tol: float = 0.051) -> bool:
    \"\"\"Совпадение значений: числа — с точностью до округления в таблице, текст — точно.\"\"\"
    na, nb = num(a), num(b)
    if na is not None and nb is not None:
        return abs(na - nb) <= tol
    ta, tb = str(a).strip(), str(b).strip()
    if ta.lower() in ('true', 'false'):  # Google Sheets выгружает логические значения как TRUE/FALSE
        return ta.lower() == tb.lower()
    return ta == tb


results, misses = [], []


def record(sheet_name: str, what: str, pairs: list[tuple[str, object, object]]) -> None:
    \"\"\"Записать итог сверки: pairs — (метка, значение в коде, значение в таблице).\"\"\"
    bad = [(k, a, b) for k, a, b in pairs if not same(a, b)]
    misses.extend((sheet_name, *m) for m in bad)
    results.append([sheet_name, what, fmt_int(len(pairs)), fmt_int(len(pairs) - len(bad)),
                    'совпадает' if not bad and pairs else 'РАСХОЖДЕНИЕ' if bad else 'нет данных'])


# 1) «Сводка v3»: показатель → значение из расчётов выше (проценты — в процентных пунктах, как в таблице)
summary = {
    'Группы и компании в пилоте': groups['units'], 'Юрлиц в исходном реестре': pilot['legal_raw'],
    'Уникальных корректно сопоставленных ИНН': pilot['legal_clean'], 'Кандидаты ≥2 000 в v3': groups['candidates'],
    'Устаревшая численность': groups['outdated'], 'Численность 18 кандидатов по исходным оценкам': kedo['hc_ref'],
    'Кандидаты со статусом 2–3': kedo['k'], 'Доля кандидатов со статусом 2–3': round(100 * kedo['share'], 1),
    'Статус 3': kedo['counts'].get(3, 0), 'Статус 2': kedo['counts'].get(2, 0), 'Статус 1': kedo['counts'].get(1, 0),
    'Статус 0': kedo['counts'].get(0, 0), 'Численность групп со статусом 3': kedo['hc_3'],
    'Численность групп со статусом 2–3': kedo['hc_23'], 'Контрольная когорта v2': kedo_v2['n'],
    'Численность контрольной когорты v2': kedo_v2['hc_ref'],
    'Доля статусов 2–3 в контрольной когорте': round(100 * kedo_v2['share'], 1),
    'ОКВЭД заполнен': round(100 * pilot['ОКВЭД'] / pilot['legal_clean'], 1),
    'Регион заполнен': round(100 * pilot['Регион'] / pilot['legal_clean'], 1),
    'СЧР заполнена': round(100 * pilot['СЧР (любой год)'] / pilot['legal_clean'], 1),
    'СЧР за 2025 заполнена': round(100 * pilot['СЧР за 2025 год'] / pilot['legal_clean'], 1),
    'Выручка у кандидатов': groups['revenue_known'], 'Свидетельства': ev_stats['total'],
    'Датированные свидетельства': ev_stats['dated'],
    'Кандидаты привязки свидетельств к юрлицам': ev_stats['legal_linked'],
}
PERCENT_ROWS = {'Доля кандидатов со статусом 2–3', 'Доля статусов 2–3 в контрольной когорте', 'ОКВЭД заполнен',
                'Регион заполнен', 'СЧР заполнена', 'СЧР за 2025 заполнена'}


def as_percent(x) -> str:
    \"\"\"Процент из ячейки: «61,1%» остаётся как есть, доля 0.611 переводится в 61.1.\"\"\"
    v = num(x)
    return x if v is None or '%' in str(x) else str(round(100 * v, 1))


s = sheet('Сводка v3')
if s is not None:
    sv = dict(zip(s.iloc[:, 0], s.iloc[:, 1]))
    record('Сводка v3', 'ключевые показатели',
           [(k, v, as_percent(sv.get(k, '(нет строки)')) if k in PERCENT_ROWS else sv.get(k, '(нет строки)'))
            for k, v in summary.items()])

# 2) «DaData — итоги 590»: статусы по пилоту и новым, полнота полей
s = sheet('DaData — итоги 590')
if s is not None:
    s = s.set_index(s.columns[0])
    pairs = []
    for st in status_ru:
        for col, scope in [('Пилот (314)', 'pilot'), ('Новые (276)', 'candidate')]:
            pairs.append((f'{st} / {col}', int(by_status.loc[st, scope]), s.loc[st, col]))
        pairs.append((f'{st} / всего', int(by_status.loc[st, 'Всего']), s.loc[st, 'Всего (590)']))
    pairs += [('Однозначно сопоставлено', reg['matched'], s.loc['Однозначно сопоставлено', 'Всего (590)']),
              ('ОКВЭД DaData', reg['okved_api'], s.loc['ОКВЭД DaData', 'Всего (590)']),
              ('ОКВЭД объединённый', reg['okved_combined'], s.loc['ОКВЭД объединённый', 'Всего (590)']),
              ('ОКВЭД у ACTIVE', reg['okved_active'], s.loc['ОКВЭД у ACTIVE', 'Всего (590)']),
              ('СЧР ФНС 2025', reg['schr_2025'], s.loc['СЧР ФНС 2025', 'Всего (590)'])]
    record('DaData — итоги 590', 'статусы и полнота полей', pairs)

# 3) «v3.7 — сравнение»: счётчики по способам поиска
s = sheet('v3.7 — сравнение')
if s is not None:
    s = s.set_index('Метод')
    col_map = {'queries': 'Запросов', 'scope_case': 'Кейсы на уровне бренда', 'scope_lead': 'Сигналы на уровне бренда',
               'rejected': 'Отклонены', 'no_relevant_result': 'Нет пригодного результата',
               'domain_unverified': 'Домен не установлен'}
    pairs = [(f'{method_ru[m]} / {c}', int(cmp37.loc[m, c]), s.loc[method_ru[m], col_map[c]])
             for m in method_ru for c in col_map]
    record('v3.7 — сравнение', 'итоги 32 запросов', pairs)

# 4) «v3.7 — бюджет»: результат формулы по каждому сценарию
s = sheet('v3.7 — бюджет')
if s is not None:
    s = s.set_index('Показатель')
    b = bud.set_index('scenario')
    rows_map = {'Всего активных часов': 'hours', 'Человеко-дней (8 ч, округлено вверх)': 'days',
                'Недель (40 ч)': 'weeks', 'Поиск и проверка КЭДО, ч': 'search_h', 'Ручная проверка юрлиц, ч': 'legal_h',
                'QA групп, ч': 'qa_h', 'Юрлиц на ручную проверку': 'legal_n', 'Групп для независимой QA': 'qa_n'}
    pairs = [(f'{row} / {sc}', round(float(b.loc[sc, col]), 2), s.loc[row, sc])
             for row, col in rows_map.items() for sc in b.index]
    dadata_row = 'DaData Максимальный, ₽/год (не куплен)'
    pairs += [(f'DaData / {sc}', DADATA_RUB_YEAR, s.loc[dadata_row, sc]) for sc in b.index]
    record('v3.7 — бюджет', 'формула трудозатрат', pairs)

# 5) Витрины дашборда DL39_*: каждая ячейка
for name, df in DL.items():
    s = sheet(name)
    if s is None:
        continue
    if list(s.columns) != list(df.columns) or len(s) != len(df):
        record(name, 'структура листа', [('столбцы и строки', f'{df.shape}', f'{s.shape}')])
        continue
    pairs = [(f'{c}[{i}]', a, b) for c in df.columns for i, (a, b) in enumerate(zip(df[c], s[c]))]
    record(name, 'все ячейки', pairs)

if results:
    show(pd.DataFrame(results, columns=['Лист таблицы', 'Что сравнивали', 'Значений', 'Совпало', 'Итог']),
         'Сверка расчёта в коде с опубликованной Google-таблицей', 'Google Sheets (CSV по открытой ссылке)',
         right=['Значений', 'Совпало'])
if misses:
    show(pd.DataFrame(misses[:20], columns=['Лист', 'Значение', 'В коде', 'В таблице']).astype(str),
         'Первые расхождения', 'сверка выше')
""")

# ---------------------------------------------------------------------------
md("""
## 11. Полное воспроизведение конвейера

**Цель:** заново выполнить десять этапов обработки из архива (от исходных файлов пилота до сравнения v3.7) и
проверить, что 29 сохранённых результатов совпадают по SHA-256. Этапы не обращаются к API и не пишут в Google Sheets.
**Ожидаемый результат:** «OK» по 10 этапам и пустой список изменённых файлов.
""")

code("""
RUN_FULL_AUDIT = True  # поставьте False, чтобы пропустить (≈5 секунд)

if RUN_FULL_AUDIT:
    run = subprocess.run([sys.executable, 'scripts/audit_release_v38.py'], cwd=ROOT, capture_output=True, text=True)
    stages = [line[4:] for line in run.stdout.splitlines() if line.startswith('OK: ')]
    audit = json.loads((ROOT / 'data/audit_v38/audit.json').read_text(encoding='utf-8')) if run.returncode == 0 else {}
    show(pd.DataFrame({
        'Проверка': ['Этапов выполнено', 'Результатов сверено по SHA-256', 'Изменённых результатов', 'Код завершения'],
        'Значение': [f'{len(stages)} из 10', fmt_int(audit.get('verified_outputs', 0)),
                     fmt_int(len(audit.get('changed_outputs', []))) if audit else '—', str(run.returncode)],
    }), 'Повторное выполнение конвейера v3.8', 'scripts/audit_release_v38.py', right=['Значение'])
    if run.returncode != 0:
        print(run.stdout[-2000:], run.stderr[-2000:])
""")

# ---------------------------------------------------------------------------
md("""
## 12. Итоги

**Цель:** собрать ключевые числа этапа 1 в одну таблицу — они посчитаны в ячейках выше, а не введены вручную.
""")

code("""
lo, hi = kedo['ci']
base = bud.set_index('scenario').loc['Базовый']
final = pd.DataFrame([
    ('1.1', 'ИНН в реестре v3.3 / действующих', f"{fmt_int(reg['total'])} / {fmt_int(reg['active'])}", 'раздел 4'),
    ('1.1', 'СЧР ФНС за 2025 год известна', f"{fmt_int(reg['schr_2025'])} ИНН", 'раздел 4'),
    ('2.1', 'Кандидатов от 2 000 сотрудников (из 26 объектов)',
     f"{groups['candidates']}, из них LE — {groups['segment_LE']}", 'раздел 5'),
    ('3.1', 'Кандидатов с признаками КЭДО уровня 2–3',
     f"{kedo['k']} из {kedo['n']} ({fmt_pct(kedo['share'])}; 95 % ДИ {fmt_pct(lo, 0)}–{fmt_pct(hi, 0)})", 'раздел 6'),
    ('3.1', 'Свидетельств КЭДО / датированных', f"{ev_stats['total']} / {ev_stats['dated']}", 'раздел 6'),
    ('этап 1', 'Трудозатраты полного объёма, человеко-дней',
     f"{int(bud.days.min())}–{int(bud.days.max())}, базовый {int(base.days)}", 'раздел 8'),
    ('этап 1', 'Срок для одного аналитика, недель (базовый)', fmt_num(base.weeks, 1), 'раздел 8'),
    ('4.1', 'Витрин дашборда / ячеек сверено с таблицей',
     f"{len(DL)} / {fmt_int(sum(len(d) * d.shape[1] for d in DL.values()))}", 'разделы 9–10'),
], columns=['Пункт ТЗ', 'Показатель', 'Значение', 'Где посчитано'])
show(final, 'Ключевые результаты этапа 1, посчитанные в ноутбуке', 'расчёты выше')
""")

md(f"""
**Ограничения.** Пилот — целевая исследовательская выборка крупных групп, а не случайная выборка рынка; доля 61,1 %
не переносится на всех работодателей. Шкала статусов КЭДО 0–3 — допущение до получения КП заказчика.
Численность групп взята из источников с разными периметрами и датами и не суммируется; фактическое число
сотрудников на КЭДО не измерено. Трудозатраты — сценарии, а не хронометраж.

**Материалы этапа 1:** [папка с комплектом]({FOLDER_URL}) ·
[Google-таблица](https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit) · [дашборд DataLens]({DASH_URL}).
""")


def main(path: str) -> None:
    """Собрать ноутбук и записать его в path."""
    nb = nbf.v4.new_notebook()
    nb.cells = cells
    nb.metadata = {
        'kernelspec': {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'},
        'language_info': {'name': 'python'},
        'colab': {'provenance': [], 'toc_visible': True},
    }
    nbf.write(nb, path)
    print(f'Ячеек: {len(cells)} → {path}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'calc.ipynb')
