#!/usr/bin/env python3
"""Шаг 1 плана: базовый список работодателей из открытых данных ФНС.

Вход (скачать с nalog.gov.ru/opendata при российском IP, положить рядом со скриптом):
  - sshr.zip   — набор 7707329152-sshr2019 «Сведения о среднесписочной численности работников организации»
                 https://file.nalog.ru/opendata/7707329152-sshr2019/data-20261125-structure-20200408.zip
  - revexp.zip — набор 7707329152-revexp «Сведения о суммах доходов и расходов ...»
                 https://file.nalog.ru/opendata/7707329152-revexp/data-20261125-structure-20180110.zip

Выход (папка out_fns/):
  - fns_schr.csv        ИНН, наименование, СЧР, дата сведений
  - fns_revexp.csv      ИНН, доходы, расходы, дата сведений
  - fns_base.csv        объединение по ИНН
  - fns_candidates.csv  СЧР >= 300 — кандидаты в периметры холдингов (шаг 2)
  - fns_target.csv      СЧР >= 2000 — самостоятельные компании целевой базы
  - fns_summary.txt     сводка для отчёта

Запуск:  python3 fns_parse.py --schr sshr.zip --rev revexp.zip
Проверка формата без полного прогона:  python3 fns_parse.py --schr sshr.zip --peek

Архивы большие (сотни МБ, тысячи XML внутри), поэтому XML читается потоково (iterparse), без распаковки на диск.
Имена тегов и атрибутов взяты из схем ФНС; если в новой версии схемы они другие, скрипт остановится
и покажет структуру первого документа — тогда поправьте словари SCHEMA ниже.
"""

import argparse
import csv
import logging
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

log = logging.getLogger("fns_parse")

# Где лежат нужные значения в XML (тег элемента -> атрибуты).
SCHEMA = {
    "doc": "Документ",  # одна запись = одна организация
    "doc_date": "ДатаСост",  # дата, на которую составлены сведения
    "np": ("СведНП", "ИННЮЛ", "НаимОрг"),  # сведения о налогоплательщике
    "schr": ("СведССЧР", "КолРаб"),  # среднесписочная численность
    "rev": ("СведДохРасх", "СумДоход", "СумРасход"),  # доходы и расходы, руб.
}


def iter_docs(zip_path):
    """Потоково отдаёт элементы <Документ> из всех XML внутри архива."""
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".xml")]
        log.info("%s: XML-файлов %d", os.path.basename(zip_path), len(names))
        for i, name in enumerate(names, 1):
            with z.open(name) as f:
                for _, el in ET.iterparse(f, events=("end",)):
                    if el.tag == SCHEMA["doc"]:
                        yield el
                        el.clear()  # освобождаем память
            if i % 500 == 0:
                log.info("обработано файлов: %d/%d", i, len(names))


def describe(el, depth=0):
    """Печатает структуру документа (для проверки схемы)."""
    print("  " * depth + f"<{el.tag}> {dict(el.attrib)}")
    for ch in el:
        describe(ch, depth + 1)


def require(el, tag, attrs, kind):
    """Найти обязательный тег; при смене схемы XML показать структуру и остановиться, не записывая пустые данные."""
    node = el.find(tag)
    if node is None or any(a not in node.attrib for a in attrs):
        log.error("Не найден %s с атрибутами %s в наборе «%s». Структура первого документа:", tag, attrs, kind)
        describe(el)
        sys.exit("Поправьте словарь SCHEMA в начале скрипта под эту структуру.")
    return node


def to_num(x):
    """Число из атрибута XML (запятая или точка как разделитель); пусто → None."""
    try:
        return float(x.replace(",", "."))
    except (AttributeError, ValueError):
        return None


def parse_schr(path):
    """Потоковый разбор набора СЧР (sshr2019): ИНН → (наименование, СЧР, дата сведений)."""
    rows, checked = {}, False
    for el in iter_docs(path):
        np_ = require(el, SCHEMA["np"][0], SCHEMA["np"][1:2], "СЧР") if not checked else el.find(SCHEMA["np"][0])
        sc = require(el, SCHEMA["schr"][0], SCHEMA["schr"][1:], "СЧР") if not checked else el.find(SCHEMA["schr"][0])
        checked = True
        if np_ is None or sc is None:
            continue
        inn = np_.get(SCHEMA["np"][1])
        rows[inn] = dict(
            inn=inn,
            name=np_.get(SCHEMA["np"][2], ""),
            schr=int(to_num(sc.get(SCHEMA["schr"][1])) or 0),
            schr_date=el.get(SCHEMA["doc_date"], ""),
        )
    return rows


def parse_rev(path):
    """Потоковый разбор набора доходов и расходов (revexp): ИНН → (доходы, расходы) в млрд руб."""
    rows, checked = {}, False
    for el in iter_docs(path):
        np_ = (
            require(el, SCHEMA["np"][0], SCHEMA["np"][1:2], "доходы/расходы")
            if not checked
            else el.find(SCHEMA["np"][0])
        )
        rv = (
            require(el, SCHEMA["rev"][0], SCHEMA["rev"][1:2], "доходы/расходы")
            if not checked
            else el.find(SCHEMA["rev"][0])
        )
        checked = True
        if np_ is None or rv is None:
            continue
        inn = np_.get(SCHEMA["np"][1])
        rows[inn] = dict(
            inn=inn,
            income_rub=to_num(rv.get(SCHEMA["rev"][1])),
            expense_rub=to_num(rv.get(SCHEMA["rev"][2])),
            rev_date=el.get(SCHEMA["doc_date"], ""),
        )
    return rows


def write_csv(path, rows, cols):
    """Записать строки в CSV (UTF-8) с заголовком cols."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main():
    """Разобрать наборы ФНС, отобрать кандидатов (СЧР ≥ 300) и целевые юрлица (≥ 2 000), записать сводку."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--schr", required=True, help="архив набора 7707329152-sshr2019")
    ap.add_argument("--rev", help="архив набора 7707329152-revexp")
    ap.add_argument("--out", default="out_fns")
    ap.add_argument("--peek", action="store_true", help="показать структуру первого документа и выйти")
    a = ap.parse_args()

    if a.peek:
        for path in filter(None, [a.schr, a.rev]):
            print(f"\n=== {path}")
            describe(next(iter_docs(path)))
        return

    os.makedirs(a.out, exist_ok=True)
    schr = parse_schr(a.schr)
    write_csv(f"{a.out}/fns_schr.csv", schr.values(), ["inn", "name", "schr", "schr_date"])
    rev = parse_rev(a.rev) if a.rev else {}
    if rev:
        write_csv(f"{a.out}/fns_revexp.csv", rev.values(), ["inn", "income_rub", "expense_rub", "rev_date"])

    # Объединение по ИНН: выручку переводим в млрд руб. для удобства
    base = []
    for inn, r in schr.items():
        x = dict(r)
        rv = rev.get(inn, {})
        x["income_bln"] = round(rv["income_rub"] / 1e9, 3) if rv.get("income_rub") is not None else ""
        x["expense_bln"] = round(rv["expense_rub"] / 1e9, 3) if rv.get("expense_rub") is not None else ""
        base.append(x)
    base.sort(key=lambda r: -r["schr"])
    cols = ["inn", "name", "schr", "schr_date", "income_bln", "expense_bln"]
    write_csv(f"{a.out}/fns_base.csv", base, cols)
    cand = [r for r in base if r["schr"] >= 300]
    target = [r for r in base if r["schr"] >= 2000]
    write_csv(f"{a.out}/fns_candidates.csv", cand, cols)
    write_csv(f"{a.out}/fns_target.csv", target, cols)

    seg = {
        "ME 2 000–4 999": sum(2000 <= r["schr"] < 5000 for r in target),
        "L 5 000–9 999": sum(5000 <= r["schr"] < 10000 for r in target),
        "LE ≥ 10 000": sum(r["schr"] >= 10000 for r in target),
    }
    lines = [
        f"Организаций с СЧР в наборе: {len(schr)}",
        f"Организаций с доходами/расходами: {len(rev)}",
        f"Совпало по ИНН: {sum(1 for r in base if r['income_bln'] != '')}",
        f"Кандидатов в периметры (СЧР ≥ 300): {len(cand)}",
        f"Юрлиц с СЧР ≥ 2 000: {len(target)}  " + "; ".join(f"{k}: {v}" for k, v in seg.items()),
        f"Дата сведений СЧР (примеры): {sorted({r['schr_date'] for r in list(schr.values())[:1000]})[:3]}",
        "Важно: это уровень юрлиц. Группы и холдинги собираются на шаге 2 (граф аффилированности),",
        "а компании со скрытой СЧР в набор не попадают — их добираем из отчётов (шаг 3).",
    ]
    open(f"{a.out}/fns_summary.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
