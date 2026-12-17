"""Сборка пилотного реестра WEI Group / КЭДО (этап 1).

Вход: raw/checko_*.txt (карточки Checko, собраны 12.12.2026), raw/tv_company.json (API «Работа России»),
      ручные таблицы ниже (публичная численность групп и свидетельства КЭДО с URL).
Выход: out/*.csv — листы для Google Sheets и данные для дашборда; out/metrics.json — метрики пилота.
Запуск из корня репозитория: python scripts/build.py (сырые данные — data/raw/, в git не входят).
Правила сегментации, дедупликации и статуса КЭДО импортируются из src/wei_kedo/rules.py — единый источник логики.
"""

import csv
import json
import logging
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from wei_kedo.rules import STATUS_LABELS, Evidence, kedo_status, segment  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("build")
os.chdir(ROOT / "data")  # пути raw/ и out/ ниже — относительно data/
os.makedirs("out", exist_ok=True)
DATE = "2026-12-12"


# ---------- 1. Юрлица из Checko ----------
def parse_rev(s):
    """'2025|3,1 трлн руб' -> (2025, 3100.0) в млрд руб."""
    if not s:
        return ("", "")
    y, v = s.split("|")
    if re.fullmatch(r"[\d.]+", v):
        return (int(y), float(v))  # уже в млрд руб.
    num = float(re.search(r"[\d,]+", v).group().replace(",", "."))
    mult = {"трлн": 1000, "млрд": 1, "млн": 0.001, "тыс": 1e-6}[re.search(r"(трлн|млрд|млн|тыс)", v).group()]
    return (int(y), round(num * mult, 3))


def parse_schr(s):
    """Строка «год|СЧР» из карточки Checko → (год, численность); пусто → ("", "")."""
    if not s:
        return ("", "")
    y, n = s.split("|")
    return (int(y), int(n))


LE = {}  # inn -> dict


def add_le(inn, name, schr, rev, okved, region, founder="", nsub="", src_note="карточка Checko", level="", parent=""):
    """Добавить юрлицо в словарь LE; выручка приводится к млрд руб., СЧР — к (год, число)."""
    sy, sn = parse_schr(schr)
    ry, rv = parse_rev(rev)
    LE[inn] = dict(
        inn=inn,
        name=name.replace('""', '"'),
        okved=okved,
        region=region,
        schr=sn,
        schr_year=sy,
        revenue_bln=rv,
        revenue_year=ry,
        founder=founder,
        n_subs=nsub,
        tree_level=level,
        tree_parent=parent,
        schr_disclosed="да" if sn != "" else "нет (скрыто/не опубликовано)",
        source_url=f"https://checko.ru/search?query={inn}",
        source_note=src_note,
        collected=DATE,
    )


for line in open("raw/checko_magnit_tree.txt", encoding="utf-8"):
    if line.startswith("#") or not line.strip():
        continue
    lev, par, name, inn, schr, rev, okv, reg, nsub = line.rstrip("\n").split(";")
    add_le(inn, name, schr, rev, okv, reg, nsub=nsub, level=lev, parent=par, src_note="Checko: дерево дочерних (ЕГРЮЛ)")
for fn in ("raw/checko_flat1.txt", "raw/checko_flat2.txt"):
    for line in open(fn, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        p = line.rstrip("\n").split(";")
        if fn.endswith("flat1.txt"):
            q, name, city, inn, schr, rev, okv, reg, f, nsub = p
        else:
            q, name, city, inn, schr, rev, okv, reg, f, nsub = p
        if inn in LE:
            continue
        add_le(inn, name, schr, rev, okv, reg, founder=f, nsub=nsub)

# ---------- 2. Проверка сопоставления по названию (ручная) ----------
# Запросы по названию без ИНН: верно ли Checko вернул нужное юрлицо (проверено вручную по ОКВЭД/региону/масштабу)
NAME_QUERIES = {
    "Корпоративный центр ИКС 5": ("9722079341", True),
    "Газпром-Медиа Холдинг": ("7728668727", True),
    "Купишуз": ("7705935687", True),
    "ВкусВилл": ("7734443270", True),
    "ОТЭКО-Портсервис": ("2352039652", True),
    "Селекти": ("7736313541", True),
    "Тулачермет": ("7105008031", True),
    "Борский стекольный завод": ("5246002261", True),
    "Почта России": ("7724490000", True),
    "Сбербанк": ("7707083893", True),
    "Столото": ("7720907300", False),
    "РИВ ГОШ": ("7735005262", False),
    "Гулливер": ("7326029150", False),
    "Санлайт": ("1657120426", False),
    "Фармация": ("7202157342", False),
    "Ижорские заводы": ("7817331034", False),
    "Красный Октябрь": ("6106000611", False),
    "Мосэнерго": ("7721604869", False),
}
BAD = {v[0] for k, v in NAME_QUERIES.items() if not v[1]}

# ---------- 3. Единицы анализа (холдинги / самостоятельные) ----------
# hc_public: численность группы из публичного источника (не ФНС), с URL и уровнем достоверности
U = [
    # id, название, тип, головная ИНН, [ИНН участников пилота], отрасль, регион HQ, hc_public, hc_src, hc_conf,
    # rev_group_bln, rev_src, pilot_group
    (
        "U01",
        "Магнит",
        "холдинг",
        "2309085638",
        None,
        "Розничная торговля",
        "Краснодарский край",
        360000,
        "https://saby.ru/reviews/staff/magnit",
        "C (кейс вендора, без даты)",
        3509.2,
        "https://ar2025.magnit.com/ (годовой отчёт 2025)",
        "H",
    ),
    (
        "U02",
        "X5",
        "холдинг",
        "9722079341",
        ["7825706086", "7715277300", "7728632689"],
        "Розничная торговля",
        "г. Москва",
        389000,
        "https://www.x5.ru/?p=99 (на 31.12.2025)",
        "A",
        4642.0,
        "МСФО 2025, new-retail.ru",
        "H",
    ),
    (
        "U03",
        "Лента",
        "холдинг",
        "7814148471",
        [],
        "Розничная торговля",
        "г. Санкт-Петербург",
        45300,
        "расчёт: 39 000 = 86% (comnews.ru, 18.07.2024)",
        "C (расчётная)",
        1104.0,
        "МСФО 2025, investfuture.ru",
        "H",
    ),
    (
        "U04",
        "Северсталь",
        "холдинг",
        "3528000597",
        [],
        "Металлургия",
        "Вологодская область",
        "",
        "не найдено за 2 запроса",
        "—",
        712.9,
        "МСФО 2025, craft.co / steelorbis",
        "H",
    ),
    (
        "U05",
        "Ростелеком",
        "холдинг",
        "7707049388",
        [],
        "Телекоммуникации",
        "г. Санкт-Петербург",
        117400,
        "https://www.comnews.ru/content/246863/ (годовой отчёт 2025)",
        "B",
        872.8,
        "МСФО 2025, cnews",
        "H",
    ),
    (
        "U06",
        "МТС",
        "холдинг",
        "7740000076",
        [],
        "Телекоммуникации",
        "г. Москва",
        "",
        "не найдено за 1 запрос",
        "—",
        800.0,
        "МСФО 2025 (>800 млрд), new-retail.ru",
        "H",
    ),
    (
        "U07",
        "ПИК",
        "холдинг",
        "7713011336",
        ["7704696570"],
        "Строительство, девелопмент",
        "г. Москва",
        "",
        "не найдено; нижняя граница = Префаб Технологии",
        "—",
        "",
        "",
        "H",
    ),
    (
        "U08",
        "РЖД",
        "холдинг",
        "7708503727",
        ["7708587205"],
        "Транспорт",
        "г. Москва",
        850000,
        "https://www.bfm.ru/news/613815 (31.07.2026, «более 850 тыс.»)",
        "B",
        "",
        "",
        "H",
    ),
    (
        "U09",
        "Аэрофлот",
        "холдинг",
        "7712040126",
        [],
        "Транспорт (авиа)",
        "г. Москва",
        "",
        "не найдено за 1 запрос",
        "—",
        900.0,
        "группа ~900 млрд, expert.ru",
        "H",
    ),
    (
        "U10",
        "Газпром-Медиа",
        "холдинг",
        "7728668727",
        ["9702024640"],
        "Медиа",
        "г. Санкт-Петербург",
        "",
        "данные ФНС за 2021, группа не найдена",
        "—",
        "",
        "",
        "H",
    ),
    (
        "U11",
        "Lamoda (ЛМ Холдинг)",
        "холдинг",
        "7705935687",
        [],
        "Онлайн-торговля",
        "г. Москва",
        11200,
        "https://new-retail.ru/novosti/retail/lamoda_sokratila_10_sotrudnikov_v_2025_godu/",
        "B",
        113.0,
        "МСФО 2025, new-retail.ru",
        "S",
    ),
    (
        "U12",
        "Wildberries (RWB)",
        "самостоятельная*",
        "7721546864",
        [],
        "Онлайн-торговля",
        "Московская область",
        "",
        "не найдено",
        "—",
        "",
        "",
        "S",
    ),
    ("U13", "Ozon", "холдинг", "7704217370", [], "Онлайн-торговля", "г. Москва", "", "не найдено", "—", "", "", "S"),
    (
        "U14",
        "Ашан",
        "самостоятельная",
        "7703270067",
        [],
        "Розничная торговля",
        "Московская область",
        24000,
        "расчёт: 23,5 тыс. = 98% (vc.ru, 2026)",
        "C (расчётная)",
        "",
        "",
        "S",
    ),
    (
        "U15",
        "ВкусВилл",
        "самостоятельная*",
        "7734443270",
        [],
        "Розничная торговля",
        "Московская область",
        29760,
        "https://saby.ru/edo/retail_and_catering/vkusvill (кейс ЭДО, без даты)",
        "C (кейс вендора, без даты)",
        "",
        "",
        "S",
    ),
    (
        "U16",
        "Лемана Про",
        "самостоятельная",
        "5029069967",
        [],
        "Розничная торговля (DIY)",
        "Московская область",
        "",
        "не искали",
        "—",
        "",
        "",
        "S",
    ),
    (
        "U17",
        "Мосэнерго",
        "холдинг (дочерняя группы)",
        "7705035012",
        [],
        "Энергетика",
        "г. Москва",
        "",
        "не искали",
        "—",
        "",
        "",
        "B",
    ),
    (
        "U18",
        "Почта России",
        "самостоятельная*",
        "7724490000",
        [],
        "Почта и курьерская деятельность",
        "г. Москва",
        "",
        "не искали",
        "—",
        "",
        "",
        "S",
    ),
    ("U19", "Сбербанк", "холдинг", "7707083893", [], "Финансы (банк)", "г. Москва", "", "не искали", "—", "", "", "S"),
    (
        "U20",
        "Тулачермет",
        "холдинг (дочерняя группы)",
        "7105008031",
        [],
        "Металлургия",
        "Тульская область",
        "",
        "не искали",
        "—",
        "",
        "",
        "B",
    ),
    (
        "U21",
        "ОТЭКО",
        "холдинг",
        "2352039652",
        [],
        "Транспорт (порт)",
        "Краснодарский край",
        3500,
        "нижняя граница: >3 500 на КЭДО (comnews.ru, 26.03.2026)",
        "B (нижняя граница)",
        "",
        "",
        "V",
    ),
    (
        "U22",
        "Selecty",
        "самостоятельная",
        "7736313541",
        [],
        "Подбор персонала",
        "г. Москва",
        "",
        "кейс HRlink: 2 232 — расходится с ФНС (65)",
        "конфликт",
        "",
        "",
        "V",
    ),
    (
        "U23",
        "НЧТЗ",
        "самостоятельная",
        "1650333930",
        [],
        "Производство труб",
        "Республика Татарстан",
        "",
        "",
        "—",
        "",
        "",
        "B",
    ),
    (
        "U24",
        "Drylock (РФ)",
        "дочерняя иностр. группы",
        "1646033958",
        [],
        "Производство гигиенических изделий",
        "Республика Татарстан",
        "",
        "",
        "—",
        "",
        "",
        "B",
    ),
    (
        "U25",
        "НЛВЗ",
        "самостоятельная",
        "4216002008",
        [],
        "Производство напитков",
        "Кемеровская область - Кузбасс",
        "",
        "",
        "—",
        "",
        "",
        "B",
    ),
    (
        "U26",
        "Борский стекольный завод",
        "дочерняя группы",
        "5246002261",
        [],
        "Производство стекла",
        "Нижегородская область",
        "",
        "",
        "—",
        "",
        "",
        "B",
    ),
    (
        "U27",
        "ГК ПИК — Префаб Технологии (дубль)",
        "—",
        "7704696570",
        None,
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "B",
    ),  # удаляется дедупликацией (входит в U07)
]
# Магнит: участники — всё дерево Checko
MAGNIT_TREE = [inn for inn, r in LE.items() if r["source_note"].startswith("Checko: дерево")]

# ---------- 4. Свидетельства КЭДО ----------
# status: 0 нет данных; 1 интерес/выбор; 2 внедрение/частичное; 3 масштабное использование
EV = [
    # unit, ИНН юрлица, тип источника, дата публикации, URL, короткая цитата (≤15 слов), бренд, масштаб, статус,
    # достоверность, канал
    (
        "U01",
        "2310031475",
        "кейс вендора",
        "н/д",
        "https://saby.ru/reviews/staff/magnit",
        "Кадровый ЭДО для 360 тысяч сотрудников «Магнита»",
        "Saby (Тензор)",
        "план: весь штат розницы и логистики; фактический охват не указан",
        2,
        "A",
        "кейсы вендоров",
    ),
    (
        "U01",
        "2723205733",
        "кейс вендора",
        "н/д",
        "https://saby.ru/articles/staff/client/samberi",
        "Сеть «Самбери» перевела 10 000 сотрудников на КЭДО в Saby",
        "Saby (Тензор)",
        "10 тыс. (98% сети)",
        3,
        "A",
        "кейсы вендоров",
    ),
    (
        "U01",
        "1648054022",
        "СМИ",
        "2025-10-21",
        "https://www.comnews.ru/digital-economy/content/241897/2025-10-21/2025-w43/1012/magnit-market-perevodit-kadrovyy-dokumentooborot-kedo-vk-hr-tek",
        "На КЭДО уже перешли более 1000 сотрудников",
        "VK HR Tek",
        ">1 000",
        2,
        "B",
        "веб-поиск + LLM",
    ),
    (
        "U03",
        "7814148471",
        "СМИ",
        "2024-07-18",
        "https://www.comnews.ru/digital-economy/content/234385/2024-07-18/2024-w29/1012/sotrudniki-lenty-pereshli-kadrovyy-elektronnyy-dokumentooborot",
        "За год к системе КЭДО подключились 86 процентов сотрудников",
        "Directum HR Pro",
        "86% (>39 тыс.)",
        3,
        "A",
        "веб-поиск + LLM",
    ),
    (
        "U04",
        "3528000597",
        "блог дочерней компании (продукт для клиентов)",
        "2024-05-24",
        "https://www.klerk.ru/blogs/severstalssc/608609/",
        "переведя 95% из них в электронный вид",
        "собственный продукт группы (Северсталь – ЦЕС)",
        "н/д (собственное использование не описано)",
        1,
        "C",
        "веб-поиск + LLM",
    ),
    (
        "U05",
        "7707049388",
        "СМИ (дочерние)",
        "2024-10-31",
        "https://www.cnews.ru/book/mutual/35/144407",
        "«Ростелеком Корпоративные системы» выбрали HRlink",
        "HRlink",
        "дочерние общества (страница закрыта проверкой на робота; заголовок — по оглавлению CNews)",
        2,
        "B",
        "веб-поиск + LLM",
    ),
    (
        "U05",
        "7707049388",
        "СМИ (дочерние)",
        "2024-09-16",
        "https://www.cnews.ru/book/mutual/35/144407",
        "«Ростелеком контакт-центр» снизил затраты на КДП … за счет внедрения HRlink",
        "HRlink",
        "дочернее общество (заголовок — по оглавлению CNews)",
        2,
        "B",
        "веб-поиск + LLM",
    ),
    (
        "U08",
        "7708503727",
        "СМИ",
        "2023-05-25",
        "https://www.comnews.ru/digital-economy/content/226351/2023-05-25/2023-w21/cifrovoy-transformacii-rzhd-skorrektirovali-podkhody",
        "активизирована работа по внедрению электронного кадрового документооборота (ЭКДО)",
        "собственная разработка",
        "193 тыс. участников ЭКДО (2023; ≈23% персонала)",
        2,
        "A",
        "веб-поиск + LLM",
    ),
    (
        "U08",
        "7708587205",
        "кейс вендора",
        "н/д",
        "https://www.diadoc.ru/success/88388-sokratili_trudozatraty_kadrovikov",
        "Сегодня к КЭДО от Контур.Диадока подключено около 3800 сотрудников",
        "Контур.КЭДО",
        "3 800 из ~5 000",
        3,
        "A",
        "кейсы вендоров",
    ),
    (
        "U09",
        "7712040126",
        "СМИ",
        "2025-04-07",
        "https://www.comnews.ru/digital-economy/content/238667/2025-04-07/2025-w15/1012/aeroflot-realizoval-elektronnyy-priyom-rabotu",
        "Платформа КЭДО Аэрофлота — уникальное на сегодняшний день цифровое решение",
        "собственная разработка",
        "электронный приём: 15 сотрудников с марта 2025",
        2,
        "A",
        "веб-поиск + LLM",
    ),
    (
        "U10",
        "7728668727",
        "кейс вендора",
        "н/д",
        "https://saby.ru/help/kedo",
        "Подключили КЭДО для 24 организаций Газпром-Медиа",
        "Saby (Тензор)",
        "24 юрлица",
        2,
        "A",
        "кейсы вендоров",
    ),
    (
        "U10",
        "9702024640",
        "вакансия (Работа России)",
        "2026-12-08",
        "https://trudvsem.ru/vacancy/card/1207700399103/b808cf98-f2df-11f1-b85c-01c9081a8830",
        "Контроль подписания кадровых документов в КЭДО и на бумажном носителе",
        "не установлен",
        "н/д",
        2,
        "B",
        "API «Работа России»",
    ),
    (
        "U11",
        "7705935687",
        "СМИ",
        "2026-07-15",
        "https://www.comnews.ru/digital-economy/content/246414/2026-07-15/2026-w29/1012/lamoda-perevela-kedo-vk-hr-tek-vsekh-sotrudnikov",
        "От бумаги отказались все 11 тыс. сотрудников",
        "VK HR Tek",
        "11 тыс. (100%)",
        3,
        "A",
        "веб-поиск + LLM",
    ),
    (
        "U14",
        "7703270067",
        "обзор (вторичный)",
        "2026-06-25",
        "https://vc.ru/dev/2995015-top-kedo-resheniy-dlya-krupnogo-biznesa",
        "23,5 тыс. подключенных сотрудников, 98% штата",
        "Directum HR Pro",
        "23,5 тыс. (98%)",
        3,
        "B",
        "веб-поиск + LLM",
    ),
    (
        "U15",
        "7734443270",
        "вакансия (сайт компании)",
        "н/д",
        "https://vkusvill.ru/job/vacancys/deloproizvoditel_v_otdel_kadrov_135856240.html",
        "Ведение архива документов в системе КЭДО",
        "не установлен",
        "н/д (вакансия снята, 404 на 13.12.2026; текст — по кэшу поиска)",
        2,
        "C",
        "веб-поиск + LLM",
    ),
    (
        "U15",
        "7734443270",
        "статья hh.ru (владелец HRlink)",
        "2023-04-19",
        "https://hh.ru/article/31493",
        "все три компании выбрали HRlink в качестве подрядчика",
        "HRlink",
        "н/д",
        2,
        "A",
        "веб-поиск + LLM",
    ),
    (
        "U21",
        "2352039652",
        "СМИ",
        "2026-03-26",
        "https://www.comnews.ru/digital-economy/content/244444/2026-03-26/2026-w13/1012/oteko-perevel-sotrudnikov-kedo-vk-tech",
        "К КЭДО уже подключены более 3500 сотрудников",
        "VK HR Tek",
        ">3 500 (план — до 7 000 к концу 2026)",
        2,
        "A",
        "кейсы вендоров",
    ),
    (
        "U22",
        "7736313541",
        "кейс вендора",
        "н/д",
        "https://companies.rbc.ru/news/QG0Id1SHXA/kak-perevesti-2-232-sotrudnikov-na-kedo-opyit-selecty/",
        "Как перевести 2 232 сотрудников на КЭДО: опыт Selecty",
        "HRlink",
        "2 232",
        3,
        "A",
        "кейсы вендоров",
    ),
    (
        "U23",
        "1650333930",
        "вакансия (Работа России)",
        "2026-10-12",
        "https://trudvsem.ru/vacancy/card/1161690125739/fb514eb8-c627-11f1-9dff-97d306130813",
        "Вести кадровое делопроизводство в КЭДО и интегрированных системах",
        "не установлен",
        "н/д",
        2,
        "B",
        "API «Работа России»",
    ),
    (
        "U24",
        "1646033958",
        "вакансия (Работа России)",
        "2026-11-24",
        "https://trudvsem.ru/vacancy/card/1121674004660/b08a6568-e800-11f1-924d-256efe424131",
        "работаем в программе 1С ЗУП, КЭДО HR Link",
        "HRlink",
        "н/д",
        2,
        "B",
        "API «Работа России»",
    ),
    (
        "U25",
        "4216002008",
        "вакансия (Работа России)",
        "2026-11-19",
        "https://trudvsem.ru/vacancy/card/1024201822721/afaa30c9-e3dd-11f1-a22f-ed849fa6b336",
        "Настройка КЭДО, личного кабинета сотрудника в 1С ЗУП",
        "1С (ЗУП / Кабинет сотрудника)",
        "н/д",
        1,
        "C",
        "API «Работа России»",
    ),
    (
        "U01",
        "2310031475",
        "СМИ",
        "2023-08-21",
        "https://www.dp.ru/a/2023/08/21/bumagi-vstol-rinok-jelektronnogo",
        "В 2022 году 99% офисных сотрудников розничной сети перешли на КЭДО",
        "не установлен",
        "99% офисных сотрудников (2022)",
        2,
        "A",
        "веб-поиск + LLM",
    ),
    (
        "U01",
        "2310031475",
        "вакансия (hh.ru)",
        "2026-11-30",
        "https://hh.ru/vacancy/139329626",
        "Ведение кадрового делопроизводства в системе кадрового электронного документооборота (КЭДО)",
        "не установлен",
        "н/д",
        2,
        "B",
        "hh.ru (сайт)",
    ),
    (
        "U02",
        "н/д: «X5, Управляющая компания»",
        "вакансия (hh.ru)",
        "2026-11-27",
        "https://hh.ru/vacancy/139736480",
        "Частичное КЭДО (не во всех процессах)",
        "не установлен",
        "частично (не во всех процессах)",
        2,
        "B",
        "hh.ru (сайт)",
    ),
    (
        "U03",
        "7814148471",
        "вакансия (hh.ru)",
        "2026-12-10",
        "https://hh.ru/vacancy/140155027",
        "Консультировать сотрудников по цифровым продуктам: КЭДО и «Лента Спутник»",
        "не установлен",
        "н/д",
        2,
        "B",
        "hh.ru (сайт)",
    ),
    (
        "U07",
        "7713011336",
        "вакансия (hh.ru)",
        "2026-11-27",
        "https://hh.ru/vacancy/137008424",
        "Обучение и консультирование юнитов по работе в АСКУД, 1С, КЭДО",
        "не установлен",
        "н/д",
        2,
        "B",
        "hh.ru (сайт)",
    ),
    (
        "U08",
        "н/д: ООО «РЖД-ТБ»",
        "вакансия (hh.ru)",
        "2026-12-11",
        "https://hh.ru/vacancy/140372367",
        "КЭДО (HR Link): внедрение и масштабирование HR Link",
        "HRlink",
        "дочернее общество, штат 14 000+",
        2,
        "B",
        "hh.ru (сайт)",
    ),
    (
        "U09",
        "7712040126",
        "вакансия (hh.ru)",
        "2026-11-29",
        "https://hh.ru/vacancy/134896791",
        "тестирование и внедрение КЭДО",
        "не установлен",
        "н/д",
        2,
        "B",
        "hh.ru (сайт)",
    ),
    (
        "U07",
        "7704696570",
        "вакансия (Работа России)",
        "2026-05-20",
        "https://trudvsem.ru/vacancy/card/1087746900933/d16355d8-5449-11f1-a9ee-9db463ad26ad",
        "КЭДО (желателен опыт КЭДО)",
        "не установлен",
        "н/д",
        1,
        "C",
        "API «Работа России»",
    ),
]
# Отклонённые кандидаты (ложные срабатывания: B2B-ЭДО, а не кадровый) — для метрики точности
REJECTED = [
    ("U02", "https://saby.ru/edo/retail_and_catering/x5_retail_group", "ЭДО с поставщиками (B2B), не КЭДО"),
    (
        "U06",
        "https://kontur.ru/press/news/46995-pobeditel_konkursa_vnedrenie_goda_na_forume_edo",
        "ЭДО актов хранения (B2B), не КЭДО",
    ),
    ("U12", "https://kontur.ru/diadoc/spravka/20866-edo_dlya_wildberries", "ЭДО с продавцами маркетплейса, не КЭДО"),
    ("U13", "https://kontur.ru/press/news/87614-ozon_i_kontur_masshtabiruyut_obmen_epd", "транспортный ЭДО, не КЭДО"),
    ("U15", "https://saby.ru/edo/retail_and_catering/vkusvill", "внутренний ЭДО товародвижения, не КЭДО"),
    ("U19", "https://hh.ru/vacancy/139417209", "ЮЗЭДО для клиентов (B2B, Сбер2B), не КЭДО"),
    (
        "U18",
        "https://www.comnews.ru/content/120185/2019-06-13/pochta-rossii-perehodit-na-elektronnyy-dokumentooborot",
        "ЕСЭД (организационно-распорядительный документооборот), не КЭДО",
    ),
    (
        "U05",
        "https://www.comnews.ru/content/241414/2025-09-24/2025-w39/1010/bft-kholding-realizoval-perevod-120-tys-sotrudnikov-pao-rostelekom-otechestvennuyu-platformu-edo-avandok",
        "ЕСЭД «Авандок» (ОРД) для 120 тыс. сотрудников, не КЭДО",
    ),
]
GROUP_SCOPE = {("U01", "2310031475")}  # кейс Saby описывает всю сеть «Магнит» (основное юрлицо — АО «Тандер»)
# какие единицы проверялись каждым каналом (для оценки полноты)
CHECKED_WEB = {
    "U01",
    "U02",
    "U03",
    "U04",
    "U05",
    "U06",
    "U08",
    "U09",
    "U12",
    "U13",
    "U15",
    "U18",
    "U22",
    "U11",
    "U14",
    "U21",
}
CHECKED_TV = {
    "U01",
    "U02",
    "U03",
    "U04",
    "U05",
    "U06",
    "U07",
    "U08",
    "U09",
    "U12",
    "U13",
    "U14",
    "U16",
    "U19",
    "U10",
    "U23",
    "U24",
    "U25",
}  # по ОГРН
CHECKED_HH = {
    "U01",
    "U02",
    "U03",
    "U04",
    "U05",
    "U06",
    "U07",
    "U08",
    "U09",
    "U10",
    "U11",
    "U12",
    "U13",
    "U14",
    "U15",
    "U16",
    "U17",
    "U18",
    "U19",
    "U20",
    "U21",
    "U26",
}  # сайт hh.ru, поиск по COMPANY_NAME, 13.12.2026
VENDOR_SCANNED = (
    set()
)  # кейсы вендоров в пилоте собирались попутно (из выдачи поиска), систематического обхода сайтов не было
TV_UNIT_INN = json.load(open("raw/tv_company.json", encoding="utf-8"))

# ---------- 5. Сборка единиц, дедупликация численности ----------
units = []
le_unit = {}
# ---------- 5a. Деревья холдингов: дочерние 1-го уровня из ЕГРЮЛ (Checko, 12.12.2026) ----------
# «Дочерняя» = юрлицо, где холдинг указан учредителем в ЕГРЮЛ. Доля не проверялась: контроль >50% — допущение,
# ликвидированные/недействующие исключены. У РЖД 482 дочерних — обработаны первые 25 (ограничение пилота).
# справочники к деревьям холдингов: регионы, ликвидированные ИНН, полные названия (данные, не код)
with open("raw/pilot_meta.json", encoding="utf-8") as meta_file:
    _fix = json.load(meta_file)
REG, LIQ, NAMES = _fix["reg"], set(_fix["liquidated"]), _fix["names_full"]
HKEY = {"x": "U02", "l": "U03", "s": "U04", "r": "U05", "m": "U06", "p": "U07", "z": "U08", "a": "U09", "g": "U10"}
HOLD_TOTALS, HOLD_KIDS, HOLD_LIQ = {}, defaultdict(list), defaultdict(int)
for line in open("raw/checko_holdings_l1.txt", encoding="utf-8"):
    if line.startswith("#") or not line.strip():
        continue
    p = line.rstrip("\n").split(";")
    if p[0] == "T":
        HOLD_TOTALS[HKEY[p[1]]] = (int(p[2]), int(p[3]))
        continue
    k, inn, name, schr, rev, reg = p[:6]
    uid = HKEY[k]
    if inn in LIQ:
        HOLD_LIQ[uid] += 1
        continue
    name = NAMES.get(inn, name).strip()
    if inn not in LE:
        add_le(
            inn,
            name,
            schr,
            rev,
            "",
            REG[int(reg)] if reg else "",
            founder="холдинг (ЕГРЮЛ)",
            level="1",
            src_note="Checko: дочерние холдинга (ЕГРЮЛ, 1-й уровень; доля не проверена)",
        )
    HOLD_KIDS[uid].append(inn)
U = [
    tuple(
        list(r[:4])
        + [((r[4] or []) + [i for i in HOLD_KIDS.get(r[0], []) if i not in (r[4] or [])]) if r[4] is not None else None]
        + list(r[5:])
    )
    for r in U
]

# ---------- 5b. Второй проход веб-поиска численности (12.12.2026) ----------
# Для групп, где в первом проходе численность не найдена или найдена только нижняя граница по ФНС.
# Правило источников то же: сторонние модельные оценки (Revelio Labs и т.п.) не принимаются;
# страница без даты -> достоверность C; «более N» -> нижняя граница.
PASS2 = {
    "U04": (50000, "hh.ru/employer/6041: «50 000 сотрудников» (без даты)", "C (без даты)"),
    "U06": (62000, "hh.kz/employer/3776: «62+ тыс. сотрудников» (без даты), нижняя граница", "C (без даты)"),
    "U07": (30000, "marketpower.pro/companies/pik: «30 тыс. сотрудников» (без даты)", "C (без даты)"),
    "U09": (36100, "rspp.ru, профиль ПАО «Аэрофлот»: «численность персонала – 36,1 тыс.» (без даты)", "C (без даты)"),
    "U13": (
        7500,
        "hh.ru/employer/2180: «7,5 тыс. IT-инженеров Ozon Tech» (итоги 2025) — нижняя граница",
        "B (нижняя граница)",
    ),
    "U16": (
        40000,
        "dreamjob.ru/employers/2878478: «более 40 тысяч сотрудников» (без даты), нижняя граница",
        "C (без даты)",
    ),
    "U18": (211600, "sostav.ru: численность сокращена до 211,6 тыс. (МСФО 2025)", "B"),
    "U19": (291800, "interfax.ru/digital/1096960: 291,8 тыс. на начало 2026", "B"),
    "U20": (18000, "hh.ru/employer/1723119: ПМХ «более 18 000 человек» (без даты), нижняя граница", "C (без даты)"),
}
PASS2_NOT_FOUND = {
    "U12": "не найдено за 2 прохода (Revelio Labs ~7 тыс. отклонён как модельная оценка)",
    "U17": "не найдено за 2 прохода",
}
PASS1_HC_FOUND = {
    "U01",
    "U02",
    "U03",
    "U05",
    "U08",
    "U11",
    "U14",
    "U15",
    "U21",
}  # публичная численность найдена в 1-м проходе
U2 = []
for row in U:
    row = list(row)
    if row[0] in PASS2:
        row[7], row[8], row[9] = PASS2[row[0]]
    if row[0] in PASS2_NOT_FOUND:
        row[8] = PASS2_NOT_FOUND[row[0]]
    if row[0] == "U20":  # по методике дочерняя сливается с конечной группой: единица = ПМХ
        row[1], row[2] = "ПМХ (Тулачермет)", "холдинг"
    U2.append(tuple(row))
U = U2

for uid, name, typ, head, members, ind, reg, hcp, hsrc, hconf, revg, revsrc, grp in U:
    if uid == "U27":
        continue  # дубль: Префаб — дочерняя ПИК, учитывается в U07
    mem = MAGNIT_TREE if members is None else [head] + [m for m in members if m != head]
    for m in mem:
        if m in le_unit and le_unit[m] != uid:
            raise SystemExit(f"Ошибка инварианта: юрлицо {m} попало в две группы: {le_unit[m]} и {uid}")
        le_unit[m] = uid
    disclosed = [LE[m]["schr"] for m in mem if m in LE and LE[m]["schr"] != ""]
    sum_disc = sum(disclosed)
    # Правило дедупликации: численность группы = max(публичная консолидированная, сумма раскрытых СЧР юрлиц периметра).
    # Сумма консолидированной и юрлиц НЕ складывается (иначе двойной учёт).
    if hcp != "":
        hc, method = (
            max(hcp, sum_disc),
            ("публичная консолидированная" if hcp >= sum_disc else "сумма СЧР юрлиц (больше публичной)"),
        )
    elif sum_disc:
        hc, method = sum_disc, "сумма СЧР раскрытых юрлиц (нижняя граница)" if typ.startswith("холдинг") else "СЧР ФНС"
    else:
        hc, method = "", "нет данных"
    if hcp != "" and str(hconf).startswith("C (расч"):
        method = "оценка: охват КЭДО / доля охвата из кейса"
    if hcp != "" and "нижняя граница" in hsrc:
        method = "публичная (нижняя граница)"
    elif hcp != "" and "без даты" in str(hconf):
        method = "публичная (без даты)"
    hc_pass = "1-й проход" if uid in PASS1_HC_FOUND else ("2-й проход" if uid in PASS2 else "")
    if hcp != "" and "кейс вендора" in str(hconf):
        method = "публичная (кейс вендора)"
    yrs = [LE[m]["schr_year"] for m in mem if m in LE and LE[m]["schr"] != ""]
    if hcp == "" and yrs and min(yrs) < 2024:
        method += f" (данные за {min(yrs)} г., устарели)"
    if uid == "U22":  # конфликт ФНС (65) и вендора (2232): приоритет ФНС, флаг
        method = "СЧР ФНС; конфликт с кейсом вендора (2 232)"
    lower_bound = "нижняя граница" in method or "нижняя граница" in str(hconf)
    # Сегмент по правилу 3.3 (в т.ч. дочерняя без собранного периметра → «не определён», а не «вне цели»)
    seg = segment(None if hc == "" else hc, lower_bound, typ)
    # выручка: группа (публичная) или головная/сумма юрлиц
    if revg != "":
        rev, rsrc = revg, revsrc
    else:
        h = LE.get(head, {})
        if h and h["revenue_year"] != "" and h["revenue_year"] >= 2024:
            rv = [
                LE[m]["revenue_bln"]
                for m in mem
                if m in LE and LE[m]["revenue_bln"] != "" and LE[m]["revenue_year"] >= 2024
            ]
            rev = round(sum(rv), 1)
            rsrc = (
                "РСБУ головной (Checko)"
                if len(rv) == 1
                else "сумма РСБУ юрлиц пилота (неполный периметр, возможны внутригрупповые обороты)"
            )
        else:
            rev, rsrc = "", "у головной нет актуальной отчётности (≤2023 или скрыта)"
    ev = [e for e in EV if e[0] == uid]
    # Статус холдинга: свидетельство по головной компании или по группе в целом — полный вес;
    # по отдельной дочерней — не выше 2 («частично»), т.к. охват группы неизвестен.
    status = kedo_status([Evidence(e[1], e[8], group_scope=(uid, e[1]) in GROUP_SCOPE) for e in ev], head)
    brands = sorted({e[6] for e in ev if e[6] != "не установлен"})
    conf_rank = {"A": 3, "B": 2, "C": 1}
    best_conf = max([e[9] for e in ev], key=lambda c: conf_rank[c], default="")
    units.append(
        dict(
            unit_id=uid,
            name=name,
            type=typ,
            head_inn=head,
            n_le=len(mem),
            industry=ind,
            region=reg,
            hc_final=hc,
            hc_method=method,
            hc_public=hcp,
            hc_public_src=hsrc,
            hc_public_conf=hconf,
            sum_schr_disclosed=sum_disc,
            n_le_schr_hidden=sum(1 for m in mem if m in LE and LE[m]["schr"] == ""),
            segment=seg,
            revenue_bln=rev,
            revenue_src=rsrc,
            kedo_status=STATUS_LABELS[status],
            kedo_brand="; ".join(brands) or "—",
            kedo_conf=best_conf or "—",
            n_evidence=len(ev),
            kedo_channels_checked=", ".join(
                c
                for c, S in (
                    ("веб+LLM", CHECKED_WEB),
                    ("API Работа России", CHECKED_TV),
                    ("hh.ru", CHECKED_HH),
                    ("кейсы вендоров", VENDOR_SCANNED),
                )
                if uid in S
            )
            or "не проверялось",
            pilot_group=grp,
            in_target="да"
            if (hc != "" and hc >= 2000)
            else ("нет" if hc != "" and seg.startswith("вне цели") else "не определено"),
        )
    )

# ---------- 6. Метрики пилота ----------
le_list = list(LE.values())
valid_le = [r for r in le_list if r["inn"] not in BAD]
m = {}
m["n_queries_companies"] = 36
m["n_units"] = len(units)
m["n_le"] = len(le_list)
m["n_le_valid"] = len(valid_le)
m["le_okved_share"] = round(sum(1 for r in valid_le if r["okved"]) / len(valid_le), 3)
m["le_region_share"] = round(sum(1 for r in valid_le if r["region"]) / len(valid_le), 3)
m["le_schr_share"] = round(sum(1 for r in valid_le if r["schr"] != "") / len(valid_le), 3)
m["le_schr_fresh_share"] = round(
    sum(1 for r in valid_le if r["schr"] != "" and r["schr_year"] >= 2024) / len(valid_le), 3
)
m["le_rev_fresh_share"] = round(
    sum(1 for r in valid_le if r["revenue_year"] != "" and r["revenue_year"] >= 2024) / len(valid_le), 3
)
heads = [LE[u["head_inn"]] for u in units if u["head_inn"] in LE]
big = [
    r
    for r in heads
    if r["revenue_bln"] != "" and r["revenue_bln"] >= 50 or r["revenue_year"] != "" and r["revenue_year"] <= 2023
]
m["heads_schr_hidden"] = f"{sum(1 for r in heads if r['schr'] == '')} из {len(heads)}"
m["name_match_precision"] = f"{sum(1 for v in NAME_QUERIES.values() if v[1])}/{len(NAME_QUERIES)}"
m["units_hc_found"] = f"{sum(1 for u in units if u['hc_final'] != '')}/{len(units)}"
m["units_segment_defined"] = f"{sum(1 for u in units if not u['segment'].startswith('не определён'))}/{len(units)}"
# КЭДО: полнота каналов относительно объединения найденного (не «истинная» полнота!)
pos_units = {e[0] for e in EV}


def ch_units(ch):
    """Множество групп, по которым канал ch дал хотя бы одно свидетельство КЭДО."""
    return {e[0] for e in EV if e[10] == ch}


for ch in ("веб-поиск + LLM", "API «Работа России»", "кейсы вендоров"):
    m[f"kedo_units_{ch}"] = len(ch_units(ch))
m["kedo_units_union"] = len(pos_units)
m["kedo_web_hit_rate_on_checked"] = f"{len(ch_units('веб-поиск + LLM') & CHECKED_WEB)}/{len(CHECKED_WEB)}"
tv_hits = sum(1 for v in TV_UNIT_INN.values() if v["hits"])
m["kedo_tv_hit_rate_on_checked"] = f"{tv_hits}/{len(TV_UNIT_INN)}"
big_known_pos = {"U01", "U03", "U08", "U10", "U11", "U14"}
m["tv_recall_on_large_known_pos"] = f"{len(ch_units('API «Работа России»') & big_known_pos)}/{len(big_known_pos)}"
m["web_false_positive_candidates_rejected"] = len(REJECTED)
m["status_distribution"] = {
    s: sum(1 for u in units if u["kedo_status"] == s) for s in sorted({u["kedo_status"] for u in units})
}
m["segment_distribution"] = {
    s: sum(1 for u in units if u["segment"] == s) for s in sorted({u["segment"] for u in units})
}
mg = [u for u in units if u["unit_id"] == "U01"][0]
m["hc_public_found_pass1"] = len(PASS1_HC_FOUND)
m["hc_pass2_searched"] = len(PASS2) + len(PASS2_NOT_FOUND)
m["hc_pass2_found"] = len(PASS2)
m["target_by_segment"] = {
    s: sum(1 for u in units if u["in_target"] == "да" and u["segment"].split(" ")[0] == s) for s in ("LE", "L", "ME")
}
m["target_n"] = sum(1 for u in units if u["in_target"] == "да")
m["target_kedo23"] = sum(1 for u in units if u["in_target"] == "да" and u["kedo_status"][0] in "23")
m["holding_trees"] = {
    u: dict(
        egrul_total=HOLD_TOTALS[u][0],
        processed=HOLD_TOTALS[u][1],
        active_added=len(HOLD_KIDS[u]),
        liquidated=HOLD_LIQ[u],
    )
    for u in HOLD_TOTALS
}
m["magnit_disclosed_sum"] = mg["sum_schr_disclosed"]
m["magnit_hidden_le"] = mg["n_le_schr_hidden"]
m["magnit_n_le"] = mg["n_le"]
json.dump(m, open("out/metrics.json", "w"), ensure_ascii=False, indent=1)


# ---------- 7. Выгрузки ----------
def wcsv(fn, rows, cols):
    """Записать строки-словари в CSV (UTF-8) с заданным порядком колонок."""
    with open(fn, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        [w.writerow([r.get(c, "") for c in cols]) for r in rows]


for r in le_list:
    r["unit_id"] = le_unit.get(r["inn"], "")
    r["match_check"] = "ошибка сопоставления по названию" if r["inn"] in BAD else "ок"
LE_COLS = [
    "inn",
    "name",
    "unit_id",
    "tree_level",
    "okved",
    "region",
    "schr",
    "schr_year",
    "schr_disclosed",
    "revenue_bln",
    "revenue_year",
    "founder",
    "n_subs",
    "match_check",
    "source_note",
    "source_url",
    "collected",
]
wcsv(
    "out/legal_entities.csv",
    sorted(le_list, key=lambda r: (r["unit_id"] or "Z", str(r["tree_level"]), r["name"])),
    LE_COLS,
)
U_COLS = [
    "unit_id",
    "name",
    "type",
    "head_inn",
    "n_le",
    "industry",
    "region",
    "hc_final",
    "hc_method",
    "segment",
    "in_target",
    "hc_public",
    "hc_public_src",
    "hc_public_conf",
    "sum_schr_disclosed",
    "n_le_schr_hidden",
    "revenue_bln",
    "revenue_src",
    "kedo_status",
    "kedo_brand",
    "kedo_conf",
    "n_evidence",
    "kedo_channels_checked",
    "pilot_group",
]
wcsv("out/units.csv", units, U_COLS)
EV_COLS = [
    "ev_id",
    "unit_id",
    "inn",
    "source_type",
    "pub_date",
    "url",
    "quote",
    "brand",
    "scale",
    "status",
    "confidence",
    "channel",
    "collected",
]
# дата сбора: свидетельства, добавленные или перепроверенные при проверке п. 3.1 ТЗ, — 13.12.2026
RECHECKED = ("hh.ru", "dp.ru", "hh.ru/article", "diadoc.ru")
wcsv(
    "out/evidence.csv",
    [
        dict(
            zip(
                EV_COLS, [f"E{i + 1:02d}", *e, "2026-12-13" if any(k in e[4] for k in RECHECKED) else DATE], strict=True
            )
        )
        for i, e in enumerate(EV)
    ],
    EV_COLS,
)
wcsv("out/rejected.csv", [dict(unit_id=a, url=b, reason=c) for a, b, c in REJECTED], ["unit_id", "url", "reason"])
log.info(
    "Собрано: %d групп, %d юрлиц, %d свидетельств, %d отклонённых", len(units), len(le_list), len(EV), len(REJECTED)
)
log.info(
    "Статусы КЭДО: %s; целевых %d, из них со статусом 2–3: %d",
    m["status_distribution"],
    m["target_n"],
    m["target_kedo23"],
)
