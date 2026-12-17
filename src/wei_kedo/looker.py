"""Плоские таблицы для дашборда в Looker Studio (п. 4.1 ТЗ).

Looker Studio лучше всего работает с одной «широкой» таблицей на уровне единицы анализа: фильтр-контрол
применяется ко всем графикам только своего источника данных, а фильтрация между источниками требует ручного
совпадения ID полей. Поэтому:

* ``groups_table`` — одна строка на группу/компанию; все фильтры ТЗ (численность и сегмент, отрасль, выручка,
  география, принадлежность к холдингу, статус и бренд КЭДО) — поля этой таблицы. Бренды группы хранятся
  текстом «HRlink | VK HR Tek» (фильтр через параметр и CONTAINS_TEXT) и флагами 0/1 по каждому бренду
  (график «бренды по числу групп» без двойного учёта численности).
* ``entities_table`` — одна строка на юрлицо, с атрибутами его группы: выборки на уровне ИНН.

Числа отдаются числами, пустые значения — пустыми ячейками (не «—»), иначе Looker Studio определит
поле как текст и не даст ползунок.
"""

from __future__ import annotations

import pandas as pd

UPDATED = "13.12.2026"

# Канонические названия брендов: в реестре один бренд записан по-разному
BRANDS = {
    "HRlink": "HRlink",
    "VK HR Tek": "VK HR Tek",
    "Saby": "Saby (Тензор)",
    "Directum HR Pro": "Directum HR Pro",
    "Контур.КЭДО": "Контур.КЭДО",
    "1С": "1С (ЗУП / Кабинет сотрудника)",
    "собствен": "Собственная разработка",
}
NO_BRAND = "Бренд не установлен"

TYPE_MAP = {
    "холдинг": "Холдинг (группа)",
    "холдинг (дочерняя группы)": "Дочерняя группа крупного холдинга",
    "самостоятельная": "Самостоятельная компания",
    "самостоятельная*": "Самостоятельная компания",
    "дочерняя группы": "Дочерняя компания (группа не собрана)",
    "дочерняя иностр. группы": "Дочерняя компания (группа не собрана)",
}

SEGMENT_ORDER = {"LE": 1, "L": 2, "ME": 3, "Вне цели (<2 000)": 4, "Не определён": 5}


def canonical_brands(raw: str) -> list[str]:
    """Разбить поле брендов реестра на канонические названия; пусто/«—» → [«Бренд не установлен»]."""
    if not raw or raw.strip() in {"—", "-"}:
        return [NO_BRAND]
    out: list[str] = []
    for part in raw.split(";"):
        part = part.strip()
        name = next((v for k, v in BRANDS.items() if k.lower() in part.lower()), part)
        if name not in out:
            out.append(name)
    return out


def clean_segment(raw: str) -> tuple[str, str]:
    """Сегмент реестра → (сегмент для фильтра, флаг «численность — нижняя граница»)."""
    lower = "Да" if "нижней границе" in raw else "Нет"
    for seg in ("LE", "L", "ME"):
        if raw == seg or raw.startswith(seg + " "):
            return seg, lower
    if raw.startswith("вне цели"):
        return "Вне цели (<2 000)", lower
    return "Не определён", lower


def _num(value: str) -> float | None:
    """Строку числа реестра в число; пусто → None (пустая ячейка в Sheets)."""
    value = (value or "").strip()
    return float(value) if value else None


def groups_table(units: pd.DataFrame) -> pd.DataFrame:
    """Таблица «LS_группы»: одна строка на единицу анализа со всеми полями фильтров п. 4.1 ТЗ."""
    rows = []
    for u in units.itertuples():
        seg, lower = clean_segment(u.segment)
        hc = _num(u.hc_final)
        status = int(u.kedo_status[0])
        brands = canonical_brands(u.kedo_brand)
        row = {
            "ID": u.unit_id,
            "Группа / компания": u.name,
            "Принадлежность к холдингу": TYPE_MAP.get(u.type, u.type),
            "ИНН головной": u.head_inn,
            "Юрлиц в периметре": int(u.n_le),
            "Отрасль": u.industry,
            "Регион штаб-квартиры": u.region,
            "Численность, чел.": hc,
            "Сегмент": seg,
            "Порядок сегмента": SEGMENT_ORDER[seg],
            "Численность — нижняя граница": lower,
            "Целевая выборка (≥2 000)": {"да": "Да", "нет": "Нет"}.get(u.in_target, "Не определено"),
            "Метод численности": u.hc_method,
            "Выручка, млрд руб.": _num(u.revenue_bln),
            "Источник выручки": u.revenue_src,
            "Статус КЭДО": u.kedo_status,
            "Статус КЭДО, код": status,
            "Бренды КЭДО": " | ".join(brands),
            "Достоверность КЭДО": "" if u.kedo_conf == "—" else u.kedo_conf,
            "Свидетельств КЭДО": int(u.n_evidence),
            "Каналы проверены": u.kedo_channels_checked,
            # показатели для карточек: доля и охват считаются суммами, чтобы работать при любом фильтре
            "Группа со статусом 2–3": 1 if status >= 2 else 0,
            "Сотрудники при статусе 3": hc if (hc and status == 3) else 0,
            "Сотрудники при статусе 2–3": hc if (hc and status >= 2) else 0,
            "Дата обновления": UPDATED,
        }
        for full in [*BRANDS.values(), NO_BRAND]:
            row[f"Бренд: {full}"] = 1 if full in brands else 0
        rows.append(row)
    return pd.DataFrame(rows)


def entities_table(legal: pd.DataFrame, groups: pd.DataFrame) -> pd.DataFrame:
    """Таблица «LS_юрлица»: юрлица периметров с атрибутами группы; ошибки сопоставления исключены."""
    g = groups.set_index("ID")
    ok = legal[(legal.match_check == "ок") & (legal.unit_id != "")]
    rows = []
    for e in ok.itertuples():
        grp = g.loc[e.unit_id]
        rows.append(
            {
                "ИНН": e.inn,
                "Юрлицо": e.name,
                "Группа / компания": grp["Группа / компания"],
                "Принадлежность к холдингу": grp["Принадлежность к холдингу"],
                "Роль в группе": "Головная" if e.inn == grp["ИНН головной"] else "Дочерняя / участник",
                "ОКВЭД": e.okved,
                "Регион": e.region,
                "СЧР, чел.": _num(e.schr),
                "Год СЧР": _num(e.schr_year),
                "Выручка юрлица, млрд руб.": _num(e.revenue_bln),
                "Год выручки": _num(e.revenue_year),
                "Отрасль группы": grp["Отрасль"],
                "Сегмент группы": grp["Сегмент"],
                "Целевая выборка (≥2 000)": grp["Целевая выборка (≥2 000)"],
                "Статус КЭДО группы": grp["Статус КЭДО"],
                "Бренды КЭДО группы": grp["Бренды КЭДО"],
                "Карточка (источник)": e.source_url,
                "Дата сбора": e.collected,
            }
        )
    return pd.DataFrame(rows)


def brand_long_table(groups: pd.DataFrame) -> pd.DataFrame:
    """Таблица «DL_группы_бренды» для DataLens: строка на пару «группа × бренд КЭДО».

    Бренд становится обычным измерением (селектор с множественным выбором). Чтобы численность группы
    с несколькими брендами не считалась дважды, на дашборде она агрегируется LOD-выражением
    ``SUM(MAX([Численность, чел.] INCLUDE [ID]))``, а группы — ``COUNTD([ID])``.
    """
    flags = [c for c in groups.columns if c.startswith("Бренд: ")]
    base = groups.drop(columns=flags)
    rows = []
    for _, g in base.iterrows():
        for brand in g["Бренды КЭДО"].split(" | "):
            rows.append({**g.to_dict(), "Бренд КЭДО": brand})
    return pd.DataFrame(rows)
