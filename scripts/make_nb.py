"""Генератор ноутбука WEI_KEDO_pilot.ipynb (ячейки описаны ниже по порядку)."""
import nbformat as nbf

cells = []
def md(s): cells.append(nbf.v4.new_markdown_cell(s.strip()))
def code(s): cells.append(nbf.v4.new_code_cell(s.strip()))

# ======================================================================
md(r"""
# Реестр крупных работодателей РФ и проникновение КЭДО — пилот (этап 1)

**Кейс:** WEI Group (через Нетологию). **Автор:** Анастасия, аналитик данных. **Данные собраны:** 12.12.2026; свидетельства КЭДО перепроверены и дополнены (hh.ru) 13.12.2026.

**Задача проекта (из ТЗ).** Сформировать базу работодателей России с численностью от 2 000 сотрудников (самостоятельные компании и холдинги), сегментировать её (ME / L / LE), определить использование кадрового электронного документооборота (КЭДО) и бренды решений, построить интерактивный дашборд.

**Задача этапа 1 и этого ноутбука.** На пилотной выборке проверить способы сбора и обработки данных и показать воспроизводимый путь от сырых данных к реестру: какие правила применяются, какие проверки проходят данные, какие метрики качества получены и какой подход рекомендуется для полного объёма.

**Как ноутбук отвечает на запрос заказчика**

| Пункт ТЗ | Вопрос | Раздел ноутбука |
|---|---|---|
| 1.1 Холдинги и юрлица по аффилированности | Из каких юрлиц состоит каждая группа? | 3, 4 |
| 1.1 Численность, выручка, отрасль, география | Что известно о каждом юрлице и группе и насколько полно? | 3, 5 |
| 1.1 Исключить двойной учёт | Как считается численность группы и где проверка? | 5 |
| 2.1 Отбор и сегменты ME / L / LE | Сколько групп в целевой базе и в каких сегментах? | 6 |
| 3.1 Статус и бренд КЭДО с источником, датой, цитатой | Какие группы используют КЭДО, какие бренды, насколько надёжно? | 7 |
| Подход к выполнению | Какой способ сбора лучше по полноте, точности, времени, стоимости? | 8, 9 |
| 4.1 Дашборд | Совпадают ли цифры с дашбордом в Google Sheets? | 10, 11 |

**Как запустить.** «Среда выполнения → Выполнить все». Ноутбук ищет папку `pilot_data` в Google Drive (папка проекта «WEI Group КЭДО — этап 1») или рядом с ноутбуком; если не найдёт — попросит загрузить архив `pilot_data.zip`. Живой запрос к API и запись в Google Sheets выключены по умолчанию (флаги в разделе 1).

**Содержание**
1. Настройка среды и параметры
2. Исходные данные: что собрано и откуда
3. Юрлица: разбор карточек, проверка сопоставления по названию
4. Холдинги: состав групп и проверка «одно юрлицо — одна группа»
5. Численность групп без двойного учёта
6. Отбор целевых групп и сегменты ME / L / LE
7. КЭДО: статусы, бренды, достоверность
8. Сравнение подходов к сбору на одной выборке
9. Пример автоматизации: API «Работа России» (по флагу)
10. Итоговые показатели и сверка с Google Sheets
11. Выгрузка результатов
12. Выводы, ограничения и рекомендации
""")

# ======================================================================
md(r"""
## 1. Настройка среды и параметры

**Зачем.** Зафиксировать библиотеки, параметры и место данных, чтобы любой человек получил те же результаты.

**Что делаем.** Подключаем библиотеки, задаём флаги (живой запрос к API, запись в Google Sheets), находим папку с данными пилота.
""")
code(r"""
# Стандартные библиотеки и pandas/matplotlib — всё есть в Colab по умолчанию
import os, sys, re, json, glob, zipfile, time, random
from collections import defaultdict, Counter

import numpy as np
import pandas as pd
import matplotlib
import matplotlib.pyplot as plt

# Воспроизводимость: версии, на которых ноутбук проверен (13.12.2026), и фиксированный seed.
# Случайных операций в расчёте нет; seed задан на случай добавления выборок на этапе 2.
TESTED_VERSIONS = {"pandas": "3.0.5", "numpy": "2.5.3", "matplotlib": "3.11.2"}
SEED = 2026
random.seed(SEED); np.random.seed(SEED)
for lib, mod in (("pandas", pd), ("numpy", np), ("matplotlib", matplotlib)):
    if mod.__version__ != TESTED_VERSIONS[lib]:
        print(f"Внимание: {lib} {mod.__version__}, ноутбук проверен на {TESTED_VERSIONS[lib]}")

pd.set_option("display.max_colwidth", 80)
pd.set_option("display.width", 160)

# --- Параметры запуска ---
RUN_LIVE_API = False      # True — выполнить живой запрос к API «Работа России» (раздел 9)
WRITE_TO_SHEETS = False   # True — записать результат в Google Sheets (раздел 11)
SPREADSHEET_ID = "1seW3v_Rvvsc_T8m7jPRG4BUuuYGn3EalfUmiHAu0xyI"   # пилотный реестр
COLLECTED = "2026-12-12"  # дата сбора данных пилота

IN_COLAB = "google.colab" in sys.modules
print("Среда:", "Google Colab" if IN_COLAB else "локальный Jupyter")
""")
code(r"""
# Поиск папки pilot_data: рядом с ноутбуком -> Google Drive (папка проекта) -> загрузка архива вручную
def find_data_dir():
    '''Вернуть путь к папке pilot_data: рядом с ноутбуком, в Google Drive или из загруженного архива.'''
    candidates = ["pilot_data", "/content/pilot_data"]
    if IN_COLAB:
        from google.colab import drive
        drive.mount("/content/drive")
        candidates += glob.glob("/content/drive/MyDrive/WEI Group КЭДО*/pilot_data")
        candidates += glob.glob("/content/drive/MyDrive/*/WEI Group КЭДО*/pilot_data")
        # архив в папке проекта на Drive
        for z in glob.glob("/content/drive/MyDrive/WEI Group КЭДО*/pilot_data.zip"):
            zipfile.ZipFile(z).extractall("/content"); candidates.insert(0, "/content/pilot_data")
    for c in candidates:
        if os.path.isfile(os.path.join(c, "groups_manual.csv")):
            return c
    if IN_COLAB:  # последний вариант — загрузить архив с компьютера
        from google.colab import files
        print("Папка pilot_data не найдена. Загрузите pilot_data.zip из папки проекта на Google Drive.")
        up = files.upload()
        for name in up:
            zipfile.ZipFile(name).extractall("/content")
        return "/content/pilot_data"
    raise FileNotFoundError("Не найдена папка pilot_data")

DATA_DIR = find_data_dir()
print("Данные:", DATA_DIR)
print(sorted(os.listdir(DATA_DIR)))
""")

# ======================================================================
md(r"""
## 2. Исходные данные: что собрано и откуда

**Зачем.** Понимать происхождение каждого числа — требование ТЗ («сохранить ссылки на источники, даты и подтверждающие фрагменты»).

| Файл | Что внутри | Как получено |
|---|---|---|
| `checko_magnit_tree.txt` | дерево «Магнита» до 2-го уровня (34 юрлица) | карточки Checko (данные ФНС/ГИР БО), скрипт в браузере |
| `checko_flat1.txt`, `checko_flat2.txt` | карточки 36 пилотных запросов: СЧР, выручка, ОКВЭД, регион | Checko, поиск по ИНН или названию |
| `checko_holdings_l1.txt` | дочерние 1-го уровня 9 холдингов (ЕГРЮЛ: холдинг — учредитель) | Checko, списки связей + карточки |
| `pilot_meta.json` | справочники: регионы, ликвидированные дочерние, полные названия, проверенные каналы | там же / журнал пилота |
| `groups_manual.csv` | 26 единиц анализа + публичная численность группы с источником | веб-поиск + LLM, ручная проверка |
| `headcount_pass2.csv` | второй проход поиска численности | веб-поиск + LLM |
| `kedo_evidence.csv` | 29 свидетельств КЭДО: ссылка, дата, цитата, бренд, статус (перепроверены по ссылкам 13.12.2026) | кейсы вендоров, СМИ, вакансии «Работы России» и hh.ru |
| `kedo_rejected.csv` | 5 отклонённых кандидатов (B2B-ЭДО вместо КЭДО) | ручная проверка |
| `name_queries.csv` | проверка сопоставления «название → ИНН» | ручная проверка |
| `tv_company.json` | вакансии по ОГРН из API «Работа России» и найденные признаки КЭДО | API opendata.trudvsem.ru |

**Ограничение среды.** Сайты ФНС и zakupki.gov.ru из-за рубежа недоступны, у Checko массовый сбор возможен только через платный API. Поэтому ноутбук **не собирает** данные заново, а обрабатывает сохранённый слепок пилота; живой запрос показан только для бесплатного API «Работа России» (раздел 9).
""")
code(r"""
P = lambda name: os.path.join(DATA_DIR, name)

groups_raw  = pd.read_csv(P("groups_manual.csv"), dtype=str).fillna("")
pass2       = pd.read_csv(P("headcount_pass2.csv"), dtype=str).fillna("")
evidence    = pd.read_csv(P("kedo_evidence.csv"), dtype=str).fillna("")
rejected    = pd.read_csv(P("kedo_rejected.csv"), dtype=str).fillna("")
name_q      = pd.read_csv(P("name_queries.csv"), dtype={"inn": str})
meta        = json.load(open(P("pilot_meta.json"), encoding="utf-8"))
tv_company  = json.load(open(P("tv_company.json"), encoding="utf-8"))

evidence["status"] = evidence["status"].astype(int)
print(f"Единиц анализа (с дублем): {len(groups_raw)}; свидетельств КЭДО: {len(evidence)}; "
      f"отклонённых кандидатов: {len(rejected)}; запросов по названию: {len(name_q)}")
groups_raw.head(3)
""")

# ======================================================================
md(r"""
## 3. Юрлица: разбор карточек и проверка сопоставления

**Зачем.** Пункт 1.1 ТЗ — по каждому юрлицу нужны численность, выручка, отрасль и география. Ключ реестра — ИНН.

**Что делаем.**
1. Разбираем текстовые выгрузки Checko в единую таблицу юрлиц.
2. Приводим выручку к млрд руб., фиксируем год показателей.
3. Отмечаем ошибки сопоставления: запрос по названию вернул не ту компанию (проверено вручную по ОКВЭД, региону, масштабу).
4. Для дочерних холдингов исключаем ликвидированные и недействующие организации.

**Результат.** Таблица `le` (одна строка — одно юрлицо) и метрики полноты.
""")
code(r"""
def parse_rev(s):
    '''Разобрать выручку вида '2025|3,1 трлн руб' или '2025|3100' (млрд) в пару (год, млрд руб.).'''
    if not s: return (None, None)
    y, v = s.split("|")
    if re.fullmatch(r"[\d.]+", v): return (int(y), float(v))
    num = float(re.search(r"[\d,]+", v).group().replace(",", "."))
    mult = {"трлн": 1000, "млрд": 1, "млн": 0.001, "тыс": 1e-6}[re.search(r"(трлн|млрд|млн|тыс)", v).group()]
    return (int(y), round(num * mult, 3))

def parse_schr(s):
    '''Разобрать СЧР вида '2023|10204' в пару (год, численность, чел.).'''
    if not s: return (None, None)
    y, n = s.split("|"); return (int(y), int(n))

LE = {}   # ИНН -> карточка юрлица
def add_le(inn, name, schr, rev, okved, region, source, level="", founder=""):
    '''Добавить юрлицо в реестр; при повторе ИНН первая запись сохраняется (дедупликация по ИНН).'''
    sy, sn = parse_schr(schr); ry, rv = parse_rev(rev)
    LE[inn] = dict(inn=inn, name=name.replace('""', '"').strip(), okved=okved, region=region,
                   schr=sn, schr_year=sy, revenue_bln=rv, revenue_year=ry,
                   tree_level=level, founder=founder, source=source)

def read_rows(fn):
    '''Построчно читать сырой файл Checko, пропуская комментарии.'''
    for line in open(P(fn), encoding="utf-8"):
        if line.startswith("#") or not line.strip(): continue
        yield line.rstrip("\n").split(";")

# 3.1. Дерево «Магнита»
for lev, par, name, inn, schr, rev, okv, reg, nsub in read_rows("checko_magnit_tree.txt"):
    add_le(inn, name, schr, rev, okv, reg, "Checko: дерево дочерних (ЕГРЮЛ)", level=lev)
MAGNIT_TREE = list(LE)

# 3.2. Карточки пилотных запросов (дубликаты ИНН не перезаписываем)
for fn in ("checko_flat1.txt", "checko_flat2.txt"):
    for q, name, city, inn, schr, rev, okv, reg, f, nsub in read_rows(fn):
        if inn not in LE:
            add_le(inn, name, schr, rev, okv, reg, "Checko: карточка", founder=f)

# 3.3. Дочерние 1-го уровня 9 холдингов; ликвидированные исключаем
HKEY, REG, LIQ, NAMES = meta["holdings_key"], meta["reg"], set(meta["liquidated"]), meta["names_full"]
HOLD_TOTALS, HOLD_KIDS, HOLD_LIQ = {}, defaultdict(list), Counter()
for p in read_rows("checko_holdings_l1.txt"):
    if p[0] == "T":                                   # строка-итог: всего дочерних в ЕГРЮЛ / обработано
        HOLD_TOTALS[HKEY[p[1]]] = (int(p[2]), int(p[3])); continue
    k, inn, name, schr, rev, reg = p[:6]
    uid = HKEY[k]
    if inn in LIQ:
        HOLD_LIQ[uid] += 1; continue
    if inn not in LE:
        add_le(inn, NAMES.get(inn, name), schr, rev, "", REG[int(reg)] if reg else "",
               "Checko: дочерние холдинга (ЕГРЮЛ; доля не проверена)", level="1", founder="холдинг (ЕГРЮЛ)")
    HOLD_KIDS[uid].append(inn)

# 3.4. Проверка сопоставления «название -> ИНН»
BAD = set(name_q.loc[name_q.match_ok == 0, "inn"])

le = pd.DataFrame(LE.values())
le["match_ok"] = ~le.inn.isin(BAD)
le["is_tree_child"] = le.source.str.startswith("Checko: дочерние холдинга")
print(f"Юрлиц всего: {len(le)}; ошибок сопоставления по названию: {(~le.match_ok).sum()}; "
      f"верно сопоставлено запросов по названию: {name_q.match_ok.sum()} из {len(name_q)}")
""")
code(r"""
# Полнота данных по юрлицам: основная выборка и дочерние холдингов отдельно
def completeness(df):
    '''Доля заполненных значений по ключевым полям юрлиц (проверка качества данных).'''
    n = len(df)
    return pd.Series({
        "юрлиц": n,
        "ОКВЭД, %": round(100 * (df.okved != "").mean(), 1),
        "регион, %": round(100 * (df.region != "").mean(), 1),
        "СЧР раскрыта, %": round(100 * df.schr.notna().mean(), 1),
        "СЧР за 2024–2025, %": round(100 * ((df.schr.notna()) & (df.schr_year >= 2024)).mean(), 1),
        "выручка за 2024–2025, %": round(100 * (df.revenue_year >= 2024).mean(), 1),
    })

valid = le[le.match_ok]
compl = pd.DataFrame({
    "Основная выборка": completeness(valid[~valid.is_tree_child]),
    "Дочерние холдингов (ЕГРЮЛ)": completeness(valid[valid.is_tree_child]),
    "Все корректные": completeness(valid),
})
compl
""")
md(r"""
**Вывод.** ОКВЭД и регион в основной выборке есть всегда, а численность (СЧР) раскрыта лишь у 38% юрлиц, за свежие годы — у 31%. У дочерних холдингов ещё меньше: около 20%. Крупнейшие компании скрывают численность, поэтому численность групп приходится брать из отчётов и СМИ (раздел 5). У дочерних из ЕГРЮЛ нет ОКВЭД: в этом пилоте его не собирали, в полном объёме он придёт через API.
""")

# ======================================================================
md(r"""
## 4. Холдинги: состав групп и проверка «одно юрлицо — одна группа»

**Зачем.** Пункт 1.1 ТЗ — перечень холдингов и входящих в них юрлиц по официальным данным об аффилированности. Это основа для исключения двойного учёта.

**Правила (методика, раздел 3 отчёта).**
- Группа = головная организация + юрлица, где она учредитель (ЕГРЮЛ). Контроль > 50% — допущение: в списках агрегатора нет долей.
- Ликвидированные и недействующие юрлица в периметр не входят.
- Дочерняя компания, найденная отдельно (Префаб Технологии, РЖДстрой, ГПМ Партнер), присоединяется к своей группе и не образует отдельную единицу.
- Каждое юрлицо относится ровно к одной группе — **проверка ниже останавливает выполнение при нарушении**.
""")
code(r"""
# Применяем второй проход поиска численности и переименование (Тулачермет -> ПМХ) к таблице групп
groups = groups_raw.copy()
for _, r in pass2.iterrows():
    i = groups.index[groups.unit_id == r.unit_id][0]
    if r.hc_public:                       # численность найдена
        groups.loc[i, ["hc_public", "hc_public_src", "hc_public_conf"]] = [r.hc_public, r.hc_public_src, r.hc_public_conf]
    else:                                 # не найдена: фиксируем причину
        groups.loc[i, "hc_public_src"] = r.hc_public_src
for uid, (new_name, new_type) in meta["rename"].items():
    groups.loc[groups.unit_id == uid, ["name", "type"]] = [new_name, new_type]

# Дубль: Префаб Технологии — дочерняя ПИК, отдельной единицей не считается
groups = groups[groups.pilot_members != "DUPLICATE_OF_U07"].reset_index(drop=True)

# Периметр каждой группы: головная + участники пилота + дочерние из ЕГРЮЛ
def members_of(r):
    '''Список ИНН юрлиц, входящих в группу r (периметр для дедупликации).'''
    if r.pilot_members == "TREE_MAGNIT":
        return MAGNIT_TREE
    mem = [r.head_inn] + [m for m in r.pilot_members.split(";") if m and m != r.head_inn]
    mem += [m for m in HOLD_KIDS.get(r.unit_id, []) if m not in mem]
    return mem

PERIMETER, le_unit = {}, {}
for _, r in groups.iterrows():
    PERIMETER[r.unit_id] = members_of(r)
    for inn in PERIMETER[r.unit_id]:
        # Проверка: юрлицо не может входить в две группы (иначе численность посчиталась бы дважды)
        assert le_unit.get(inn, r.unit_id) == r.unit_id, f"ИНН {inn} в двух группах: {le_unit[inn]} и {r.unit_id}"
        le_unit[inn] = r.unit_id
le["unit_id"] = le.inn.map(le_unit).fillna("")

print(f"Групп и компаний: {len(groups)}; юрлиц в периметрах: {len(le_unit)}")
print("Проверка «одно юрлицо — одна группа»: пройдена")
""")
code(r"""
# Деревья холдингов: сколько дочерних в ЕГРЮЛ, сколько обработано и сколько отсеяно как ликвидированные
trees = pd.DataFrame([
    {"unit_id": u, "группа": groups.set_index("unit_id").name[u],
     "дочерних в ЕГРЮЛ": t[0], "обработано": t[1], "ликвидировано/недействующие": HOLD_LIQ[u],
     "добавлено в реестр": len(HOLD_KIDS[u]), "юрлиц в периметре": len(PERIMETER[u])}
    for u, t in HOLD_TOTALS.items()])
trees.loc["Итого"] = ["", "", trees.iloc[:, 2].sum(), trees.iloc[:, 3].sum(), trees.iloc[:, 4].sum(), trees.iloc[:, 5].sum(), ""]
trees
""")
md(r"""
**Вывод.** По 9 холдингам в ЕГРЮЛ 744 дочерних; обработано 304 (у РЖД — первые 25 из 482), из них 17% уже ликвидированы. Без фильтра статуса в базу попали бы несуществующие компании. Нарушений правила «одно юрлицо — одна группа» нет.
""")

# ======================================================================
md(r"""
## 5. Численность групп без двойного учёта

**Зачем.** Пункт 1.1 ТЗ — численность холдинга в целом без двойного учёта сотрудников.

**Правило дедупликации.** Численность группы = **max**(публичная консолидированная численность; сумма раскрытых СЧР юрлиц периметра). Эти величины **не складываются**: консолидированная цифра уже включает дочерние.

Если публичной цифры нет и часть юрлиц скрыта, сумма раскрытых СЧР — только **нижняя граница**. Данные старше двух лет помечаются как устаревшие. При конфликте ФНС и кейса вендора приоритет у ФНС с флагом (Selecty).
""")
code(r"""
STATUS = {0: "0 — нет данных", 1: "1 — интерес/выбор", 2: "2 — внедрение/частично", 3: "3 — используется масштабно"}

def headcount(r, mem):
    '''Итоговая численность группы: max(публичная; сумма раскрытых СЧР), без сложения величин.'''
    hcp = int(r.hc_public) if r.hc_public else None
    disclosed = [LE[m] for m in mem if m in LE and LE[m]["schr"] is not None]
    sum_disc = sum(d["schr"] for d in disclosed)
    if hcp is not None:                               # есть публичная цифра — берём максимум, не складываем
        hc = max(hcp, sum_disc)
        method = "публичная консолидированная" if hcp >= sum_disc else "сумма СЧР юрлиц (больше публичной)"
        if r.hc_public_conf.startswith("C (расч"): method = "оценка: охват КЭДО / доля охвата из кейса"
        if "нижняя граница" in r.hc_public_src: method = "публичная (нижняя граница)"
        elif "без даты" in r.hc_public_conf: method = "публичная (без даты)"
        if "кейс вендора" in r.hc_public_conf: method = "публичная (кейс вендора)"
    elif sum_disc:                                    # только сумма раскрытых СЧР
        hc = sum_disc
        method = "сумма СЧР раскрытых юрлиц (нижняя граница)" if r.type.startswith("холдинг") else "СЧР ФНС"
        oldest = min(d["schr_year"] for d in disclosed)
        if oldest < 2024: method += f" (данные за {oldest} г., устарели)"
    else:
        hc, method = None, "нет данных"
    if r.unit_id == "U22": method = "СЧР ФНС; конфликт с кейсом вендора (2 232)"
    return hc, method, sum_disc, sum(1 for m in mem if m in LE and LE[m]["schr"] is None)

rows = []
for _, r in groups.iterrows():
    hc, method, sum_disc, hidden = headcount(r, PERIMETER[r.unit_id])
    rows.append(dict(unit_id=r.unit_id, name=r["name"], n_le=len(PERIMETER[r.unit_id]), hc_public=r.hc_public,
                     sum_schr_disclosed=sum_disc, n_le_schr_hidden=hidden, hc_final=hc, hc_method=method))
hc_table = pd.DataFrame(rows)
hc_table["hc_final"] = hc_table.hc_final.astype("Int64")

# Проверка правила: итог никогда не меньше ни одной из двух оценок и не равен их сумме
chk = hc_table.dropna(subset=["hc_final"])
pub = pd.to_numeric(chk.hc_public, errors="coerce").fillna(0)
assert (chk.hc_final >= pub).all() and (chk.hc_final >= chk.sum_schr_disclosed).all()
assert not ((pub > 0) & (chk.sum_schr_disclosed > 0) & (chk.hc_final == pub + chk.sum_schr_disclosed)).any()
print("Проверка правила дедупликации: пройдена")
hc_table[["name", "n_le", "hc_public", "sum_schr_disclosed", "n_le_schr_hidden", "hc_final", "hc_method"]]
""")
code(r"""
# Наглядно: публичная численность группы против суммы раскрытых СЧР её юрлиц (лог. шкала)
d = hc_table[(hc_table.hc_public != "") & (hc_table.sum_schr_disclosed > 0)].copy()
d["hc_public"] = d.hc_public.astype(int)
d = d.sort_values("hc_public")
fig, ax = plt.subplots(figsize=(9, 4.5))
ax.barh(d["name"], d["hc_public"], color="#1f5499", label="публичная численность группы")
ax.barh(d["name"], d["sum_schr_disclosed"], color="#9cc3e6", label="сумма раскрытых СЧР юрлиц")
ax.set_xscale("log"); ax.set_xlabel("сотрудников, чел. (лог. шкала)")
med = (d.sum_schr_disclosed / d.hc_public).median()
ax.set_title(f"Раскрытые СЧР дают медианно {med:.0%} численности группы — складывать с публичной цифрой нельзя", fontsize=10)
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2, frameon=False)
fig.text(0.01, -0.06, "Рисунок — Публичная численность групп и сумма раскрытых СЧР. Источник: Checko (данные ФНС), отчёты и СМИ; 12.12.2026", fontsize=8)
plt.tight_layout(); plt.show()
""")
md(r"""
**Вывод.** Сумма раскрытых СЧР у всех холдингов с публичной цифрой — лишь небольшая часть группы (у «Магнита» 27 тыс. из 360 тыс.), поэтому итог определяет консолидированная численность, а сложение дало бы двойной учёт. Исключение — «Газпром-Медиа»: публичной цифры нет, и сумма раскрытых СЧР 7 юрлиц (данные 2021 г.) даёт нижнюю границу 2 022 человек.
""")

# ======================================================================
md(r"""
## 6. Отбор целевых групп и сегменты ME / L / LE

**Зачем.** Пункт 2.1 ТЗ — отобрать самостоятельные компании и холдинги от 2 000 сотрудников и распределить по сегментам.

**Правила.** ME — 2 000–4 999, L — 5 000–9 999, LE — 10 000 и более; иначе «вне цели» или «не определён». Порог применяется к группе после дедупликации; дочерняя компания с численностью меньше 2 000 не считается «вне цели», пока не собран периметр её группы (для иностранной группы — российские юрлица). Если известна только нижняя граница, сегмент помечается «по нижней границе» (для LE пометка не нужна — у сегмента нет верхней границы).
""")
code(r"""
def segment(hc, method, typ):
    '''Сегмент ME/L/LE по численности группы с пометками «по нижней границе» и «не определён».'''
    if hc is None: return "не определён"
    lower = "нижняя граница" in method
    if hc < 2000:
        if typ.startswith("дочерняя"):   # оценивается в составе своей группы; периметр не собран
            return f"не определён (дочерняя, группа не собрана; юрлицо {hc})"
        return f"не определён (≥{hc})" if lower else "вне цели (<2 000)"
    seg = "LE" if hc >= 10000 else ("L" if hc >= 5000 else "ME")
    return seg + (" (по нижней границе)" if lower and seg in ("ME", "L") else "")

units = groups.merge(hc_table[["unit_id", "n_le", "sum_schr_disclosed", "n_le_schr_hidden", "hc_final", "hc_method"]], on="unit_id")
units["hc_final"] = units.hc_final.astype("Int64")   # целые числа, пропуск = <NA>
units["segment"] = [segment(h if pd.notna(h) else None, m, t) for h, m, t in zip(units.hc_final, units.hc_method, units.type)]
units["in_target"] = ["да" if pd.notna(h) and h >= 2000 else ("нет" if s.startswith("вне цели") else "не определено") for h, s in zip(units.hc_final, units.segment)]
units["seg_base"] = units.segment.str.extract(r"^(LE|L|ME)")[0].fillna(units.segment.str.extract(r"^(вне цели|не определён)")[0])

seg_tab = (units.groupby("seg_base", dropna=False)
           .agg(групп=("unit_id", "count"), сотрудников=("hc_final", "sum"))
           .reindex(["LE", "L", "ME", "вне цели", "не определён"]).fillna(0).astype(int))
print("Целевых групп (≥ 2 000):", (units.in_target == "да").sum())
seg_tab
""")

# ======================================================================
md(r"""
## 7. КЭДО: статусы, бренды, достоверность

**Зачем.** Пункт 3.1 ТЗ — признаки использования, внедрения или выбора КЭДО, бренды и масштаб; каждое утверждение с источником, датой и цитатой.

**Шкала статусов (допущение: КП заказчика нет).** 0 — нет данных; 1 — интерес/выбор; 2 — внедрение/частично; 3 — масштабно (≥ 50% персонала).
**Правило группы.** Свидетельство по головной компании или по группе в целом даёт полный вес; по отдельной дочерней — не выше 2: охват группы неизвестен.
**Достоверность.** A — кейс вендора или публикация с названием компании; B — вакансия или вторичный пересказ; C — косвенный признак, источник без даты, расчёт.
**Фильтр.** Упоминания B2B-ЭДО (поставщики, УПД, маркетплейсы) и ЭДО организационно-распорядительных документов (ЕСЭД) статус КЭДО не дают — отклонённые кандидаты ниже.
**Масштаб.** Статус 3 ставится только по фактическому охвату ≥ 50% персонала; план внедрения («КЭДО для всего штата») даёт не выше 2.
""")
code(r"""
GROUP_SCOPE = {tuple(x) for x in meta["group_scope"]}   # свидетельство описывает всю группу
CONF_RANK = {"A": 3, "B": 2, "C": 1}

def kedo_for(r):
    '''Статус, бренды, достоверность и число свидетельств КЭДО для группы r (правило: дочерняя → не выше 2).'''
    ev = evidence[evidence.unit_id == r.unit_id]
    st = [e.status if (e.inn == r.head_inn or (r.unit_id, e.inn) in GROUP_SCOPE) else min(e.status, 2) for e in ev.itertuples()]
    brands = sorted({b for b in ev.brand if b != "не установлен"})
    conf = max(ev.confidence, key=lambda c: CONF_RANK[c], default="—")
    return pd.Series({"kedo_status": STATUS[max(st, default=0)], "kedo_brand": "; ".join(brands) or "—",
                      "kedo_conf": conf, "n_evidence": len(ev)})

units = pd.concat([units, units.apply(kedo_for, axis=1)], axis=1)

# Проверка: у каждого свидетельства есть ссылка, цитата и известная группа
assert evidence.url.str.startswith("http").all() and (evidence.quote != "").all()
assert evidence.unit_id.isin(units.unit_id).all()

print("Распределение статусов:", units.kedo_status.value_counts().sort_index().to_dict())
print("Отклонено ложных кандидатов:", len(rejected))
evidence[["unit_id", "source_type", "pub_date", "brand", "status", "confidence", "channel", "quote"]].head(8)
""")
code(r"""
# Статусы внутри сегментов и бренды по числу групп
order = ["LE", "L", "ME", "вне цели", "не определён"]
pivot = pd.crosstab(units.seg_base, units.kedo_status).reindex(order).fillna(0)[list(STATUS.values())[::-1]]
brand_cnt = Counter(b for s in units.kedo_brand for b in s.split("; ") if b != "—")

fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4))
colors = {"3 — используется масштабно": "#1f5499", "2 — внедрение/частично": "#6b9ed8",
          "1 — интерес/выбор": "#c1d8f4", "0 — нет данных": "#d8d8d8"}
left = pd.Series(0, index=pivot.index, dtype=float)
for col in pivot.columns:
    a1.barh(pivot.index, pivot[col], left=left, color=colors[col], label=col); left += pivot[col]
le_share = (pivot.loc["LE", ["3 — используется масштабно", "2 — внедрение/частично"]].sum() / pivot.loc["LE"].sum())
a1.invert_yaxis(); a1.set_xlabel("групп, ед."); a1.legend(fontsize=8, loc="lower right")
a1.set_title(f"В сегменте LE признаки внедрения КЭДО у {le_share:.0%} групп", fontsize=10)
b = pd.Series(brand_cnt).sort_values()
a2.barh(b.index, b.values, color="#1f5499"); a2.set_xlabel("групп, ед."); a2.xaxis.get_major_locator().set_params(integer=True)
a2.set_title(f"Чаще всего встречается {b.index[-1]} ({b.values[-1]} гр.)", fontsize=10)
fig.text(0.01, -0.03, "Рисунок — Статусы и бренды КЭДО в пилоте. Источник: лист «КЭДО свидетельства», данные на 13.12.2026", fontsize=8)
plt.tight_layout(); plt.show()
""")
md(r"""
**Вывод.** Бренды считаются по числу групп, а не по сотрудникам: иначе одна дочерняя компания с КЭДО приписала бы бренду весь персонал холдинга (РЖД — 850 тыс. из-за «РЖДстроя» с 3,8 тыс.). Группы мультибрендовые (у «Магнита» — Saby и VK HR Tek), поэтому бренд нужно хранить на уровне юрлица.
""")

# ======================================================================
md(r"""
## 8. Сравнение подходов к сбору на одной выборке

**Зачем.** Требование ТЗ — протестировать подходы и предложить оптимальный по качеству, трудозатратам и стоимости.

**Как считаем.** Полнота и точность — по данным пилота (код ниже). Время и стоимость — по журналу пилота и тарифам из отчёта (константы, отмечены в таблице). Полнота каналов КЭДО считается относительно объединения найденного, поэтому это **верхняя** оценка.
""")
code(r"""
def ch_units(channel):
    '''Группы, по которым канал channel дал хотя бы одно свидетельство КЭДО.'''
    return set(evidence.loc[evidence.channel == channel, "unit_id"])
WEB, TV, VENDOR, HH = "веб-поиск + LLM", "API «Работа России»", "кейсы вендоров", "hh.ru (сайт)"
checked_web, checked_tv, checked_hh = set(meta["checked_web"]), set(meta["checked_tv"]), set(meta["checked_hh"])
tv_hits = sum(1 for v in tv_company.values() if v["hits"])
big_known = {"U01", "U03", "U08", "U10", "U11", "U14"}         # крупные известные пользователи КЭДО
heads = valid[valid.inn.isin(groups.head_inn)]
pass1 = set(meta["pass1_hc_found"])

def share(a, b):
    '''Строка «a из b (p%)» для таблиц полноты.'''
    return f"{a} из {b} ({round(100*a/b)}%)"
base = valid[~valid.is_tree_child]

comparison = pd.DataFrame([
    ["1. Реестровые данные через агрегатор (Checko)",
     f"ОКВЭД/регион 100%; СЧР {share(base.schr.notna().sum(), len(base))}; у головных скрыта СЧР: {share(heads.schr.isna().sum(), len(heads))}",
     f"по названию верно {share(int(name_q.match_ok.sum()), len(name_q))}; в списках дочерних {share(sum(HOLD_LIQ.values()), sum(t[1] for t in HOLD_TOTALS.values()))} ликвидированы",
     "1–2 с на карточку*", "пилот бесплатно; массово — API-тариф*",
     "Основа реестра, ключ — только ИНН; численность крупнейших групп отсюда не получить"],
    ["2. Веб-поиск + LLM",
     f"численность групп: 1-й проход 6 из 9*, 2-й — {share((pass2.hc_public != '').sum(), len(pass2))}; КЭДО: {share(len(ch_units(WEB) & checked_web), len(checked_web))}",
     f"{len(ch_units(WEB))} групп со свидетельствами, все верны после правила «КЭДО ≠ B2B-ЭДО»; без него было бы +{len(rejected)} ложных",
     "1–3 мин на группу*", "в рамках подписки; через API ≈150–350 $ на полный объём*",
     "Лучший канал для КЭДО у крупных групп и для скрытой численности"],
    ["3. API «Работа России»",
     f"признак КЭДО: {share(tv_hits, len(tv_company))} юрлиц; у крупных известных пользователей {share(len(ch_units(TV) & big_known), len(big_known))}",
     f"{tv_hits} из {tv_hits} упоминаний верны (1 — «желателен опыт»)", "2–10 с на компанию*", "бесплатно",
     "Дешёвый сигнал для средних компаний; для крупных нужен hh.ru"],
    ["3а. Вакансии hh.ru (сайт, поиск по названию работодателя)",
     f"признак КЭДО: {share(len(ch_units(HH)), len(checked_hh))} групп; у крупных известных пользователей {share(len(ch_units(HH) & big_known), len(big_known))}",
     "все верны после фильтра (1 ложный: ЮЗЭДО Сбер2B — B2B)", "1–2 мин на группу (поиск + открытие вакансий)*",
     "бесплатно через сайт; массово — API hh.ru с токеном приложения*",
     "Лучший вакансийный канал для крупных групп; для массового сбора нужен API-токен"],
    ["4. Кейсы вендоров",
     f"{len(ch_units(VENDOR))} групп с подтверждением; только публичные клиенты",
     "высокая (уровень A); часть названий не сопоставляется с ИНН", "2–3 дня на обход 10–15 сайтов*", "бесплатно",
     "Обязательный канал: даёт бренд и масштаб"],
    ["5. Комбинированный (рекомендуется)",
     f"КЭДО: {share(evidence.unit_id.nunique(), len(units))} групп; численность: {share(units.hc_final.notna().sum(), len(units))}",
     "каждая строка со ссылкой, датой и цитатой", "3–5 мин на группу с проверкой*", "бесплатные источники + 1 платный API*",
     "Рекомендуемый процесс для полного объёма"],
], columns=["Вариант", "Полнота", "Точность", "Время", "Стоимость", "Вывод"])
print("* — константы из журнала пилота и тарифов (см. отчёт, разделы 2 и 6); остальное посчитано по данным.")
comparison
""")
md(r"""
**Вывод.** Ни один канал не покрывает задачу целиком: реестр через агрегатор даёт структуру и ИНН, но не численность крупнейших групп; веб-поиск с LLM закрывает численность и КЭДО у крупных; «Работа России» полезна для средних компаний; кейсы вендоров дают бренд и масштаб. Рекомендуется комбинированный процесс с выборочной ручной проверкой 10%.
""")

# ======================================================================
md(r"""
## 9. Пример автоматизации: API «Работа России»

**Зачем.** Показать, что сбор признаков КЭДО из вакансий полностью автоматизируется и работает из Colab без ключа.

**Что делаем.** По ОГРН работодателя получаем его открытые вакансии и ищем в тексте словарь КЭДО и брендов. Чтобы не перегружать API, по умолчанию выполняется только для одного работодателя и только при `RUN_LIVE_API = True`; иначе показываем сохранённый результат пилота.
""")
code(r"""
import urllib.request

KEDO_PATTERN = re.compile(r"(КЭДО|ЭКДО|кадров\w* электронн\w* документооборот\w*|электронн\w* кадров\w* документооборот\w*|"
                          r"кадров\w* ЭДО|HRlink|Saby Staff|Контур\.?КЭДО|Directum|VK HR Tek|EmplDocs|1С:?\s?Кабинет сотрудника)", re.I)

def kedo_in_vacancies(ogrn, max_pages=3):
    '''Вакансии работодателя по ОГРН в API «Работа России» и упоминания КЭДО (фрагмент ±70 символов).'''
    hits, n, page = [], 0, 0
    while page < max_pages:
        url = f"http://opendata.trudvsem.ru/api/v1/vacancies/company/{ogrn}?limit=100&offset={page}"
        data = json.load(urllib.request.urlopen(url, timeout=40))
        vacs = (data.get("results") or {}).get("vacancies") or []
        for v in vacs:
            v = v["vacancy"]; n += 1
            text = " ".join(str(v.get(k, "")) for k in ("job-name", "duty", "requirements"))
            m = KEDO_PATTERN.search(text)
            if m:
                hits.append((v.get("creation-date"), v.get("vac_url"), text[max(0, m.start()-70): m.end()+70]))
        page += 1
        if page * 100 >= data.get("meta", {}).get("total", 0): break
        time.sleep(0.3)
    return n, hits

if RUN_LIVE_API:
    n, hits = kedo_in_vacancies("1087746900933")   # ООО «Префаб Технологии» (группа ПИК)
    print(f"Вакансий: {n}; с признаками КЭДО: {len(hits)}"); [print(h[:2]) for h in hits[:3]]
else:
    saved = pd.DataFrame([{"ИНН": k, "вакансий": v["n_vac"], "с признаком КЭДО": len(v["hits"]), "сек": v["sec"]}
                          for k, v in tv_company.items()])
    print("Сохранённый результат пилота (20 юрлиц):"); display(saved.sort_values("с признаком КЭДО", ascending=False).head(8))
""")

# ======================================================================
md(r"""
## 10. Итоговые показатели и сверка с Google Sheets

**Зачем.** Убедиться, что реестр и дашборд в Google Sheets показывают те же цифры, что получены кодом (блок «Проверка» плана работ).

**Что делаем.** Считаем ключевые показатели дашборда и сравниваем с эталонными значениями из листа «Сводка» на 13.12.2026. Любое расхождение остановит выполнение.
""")
code(r"""
t = units[units.in_target == "да"]
hc_t = t.hc_final.sum()
k3 = t[t.kedo_status.str[0] == "3"].hc_final.sum()
k23 = t[t.kedo_status.str[0].isin(["2", "3"])].hc_final.sum()

summary = {
    "Групп и компаний": len(units),
    "Юрлиц в реестре": len(le),
    "Целевых групп (≥ 2 000)": len(t),
    "  из них LE / L / ME": "/".join(str((t.seg_base == s).sum()) for s in ("LE", "L", "ME")),
    "Сотрудников в целевых группах": int(hc_t),
    "Целевых со статусом КЭДО 2–3": f"{t.kedo_status.str[0].isin(['2','3']).sum()} из {len(t)}",
    "Проникновение по группам": f"{t.kedo_status.str[0].isin(['2','3']).mean():.0%}",
    "Проникновение по сотрудникам": f"{k3/hc_t:.0%} – {k23/hc_t:.0%}",
    "Статусы 3/2/1/0": "/".join(str((units.kedo_status.str[0] == s).sum()) for s in "3210"),
    "Свидетельств / отклонено": f"{len(evidence)} / {len(rejected)}",
}
display(pd.Series(summary, name="значение").to_frame())

# Эталон — лист «Сводка» и «Дашборд» в Google Sheets (13.12.2026)
EXPECTED = {"Групп и компаний": 26, "Юрлиц в реестре": 321, "Целевых групп (≥ 2 000)": 19,
            "Сотрудников в целевых группах": 2579182, "Статусы 3/2/1/0": "4/11/2/9"}
for k, v in EXPECTED.items():
    assert summary[k] == v, f"Расхождение с Google Sheets: {k} = {summary[k]}, ожидалось {v}"
print("Сверка с Google Sheets: все показатели совпали")
""")
code(r"""
# Кому продавать: целевые группы без признаков внедрения (статус 0–1), по убыванию численности
whitespace = (t[t.kedo_status.str[0].isin(["0", "1"])]
              .sort_values("hc_final", ascending=False)[["name", "hc_final", "industry", "kedo_status", "hc_public_conf"]]
              .rename(columns={"name": "группа", "hc_final": "сотрудников", "industry": "отрасль",
                               "kedo_status": "статус КЭДО", "hc_public_conf": "достоверность численности"}))
whitespace
""")

# ======================================================================
md(r"""
## 11. Выгрузка результатов

**Зачем.** Передать результат в реестр (Google Sheets), на котором построен дашборд, и сохранить CSV для DataLens и архива.

**Что делаем.** Сохраняем три таблицы в CSV. При `WRITE_TO_SHEETS = True` в Colab записываем лист «Группы и компании» в таблицу проекта (нужна авторизация Google и права на редактирование).
""")
code(r"""
os.makedirs("out", exist_ok=True)
U_COLS = ["unit_id", "name", "type", "head_inn", "n_le", "industry", "region", "hc_final", "hc_method", "segment", "in_target",
          "hc_public", "hc_public_src", "hc_public_conf", "sum_schr_disclosed", "n_le_schr_hidden",
          "kedo_status", "kedo_brand", "kedo_conf", "n_evidence", "pilot_group"]
units[U_COLS].to_csv("out/units.csv", index=False)
le.to_csv("out/legal_entities.csv", index=False)
evidence.to_csv("out/evidence.csv", index=False)
print("Сохранено:", sorted(os.listdir("out")))

if WRITE_TO_SHEETS and IN_COLAB:
    from google.colab import auth
    import gspread
    from google.auth import default
    auth.authenticate_user()
    gc = gspread.authorize(default()[0])
    ws = gc.open_by_key(SPREADSHEET_ID).worksheet("Группы и компании")
    df = units[U_COLS].astype(object).where(units[U_COLS].notna(), "")
    ws.update(range_name="A1", values=[U_COLS] + df.values.tolist())   # пример: перезапись листа групп
    print("Записано в Google Sheets")
""")

# ======================================================================
md(r"""
## 12. Выводы, ограничения и рекомендации

**Ответ на запрос заказчика (этап 1).**
1. **База компаний и холдингов (1.1).** Состав групп строится по ЕГРЮЛ через агрегатор: для 10 холдингов пилота собраны 283 юрлица. Правило «одно юрлицо — одна группа» и правило дедупликации (max, а не сумма) проверяются кодом. Главный барьер — скрытая численность: у 18 из 26 головных компаний СЧР не раскрыта, поэтому численность групп берётся из отчётов и СМИ с уровнем достоверности.
2. **Отбор и сегменты (2.1).** В пилоте 19 целевых групп: LE — 16, L — 1, ME — 2. Сегменты по нижней границе помечены; дочерняя компания без собранного периметра группы получает «не определён», а не «вне цели».
3. **КЭДО (3.1).** 29 свидетельств с источником, датой и цитатой, все ссылки перепроверены 13.12.2026; 8 ложных кандидатов отклонены правилом «КЭДО ≠ B2B-ЭДО / ЕСЭД». Каналы: веб-поиск + LLM, кейсы вендоров, вакансии «Работы России» и hh.ru; резюме и тендеры в пилоте недоступны. Шкала статусов — допущение до получения КП заказчика.
4. **Подход.** Рекомендуется комбинированный процесс: агрегатор/ФНС → граф аффилированности → численность групп из отчётов → три канала КЭДО → ручная проверка 10%. Оценка — 25–32 человеко-дня, 6–8 недель, один платный API (отчёт, раздел 6).

**Ограничения.**
- Пилотная выборка смещена к известным пользователям КЭДО: доли (63% групп, 3–74% персонала) — проверка метода, а не оценка рынка.
- Доли холдингов в дочерних не проверены; у РЖД обработаны 25 из 482 дочерних.
- Численность части групп — страницы без даты или нижние границы (уровень C).
- Ноутбук обрабатывает сохранённый слепок пилота: сайты ФНС из-за рубежа недоступны, массовый сбор Checko — только через API по договору.

**Что изменится на этапе 2.** Входные файлы `checko_*.txt` заменяются ответами API (DaData / Checko API) и выгрузками ФНС с Mac с российским IP; логика разделов 3–10 остаётся той же.
""")

nb = nbf.v4.new_notebook()
nb["cells"] = cells
nb["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                  "language_info": {"name": "python"}, "colab": {"provenance": [], "toc_visible": True}}
nbf.write(nb, "WEI_KEDO_pilot.ipynb")
print("cells:", len(cells))
