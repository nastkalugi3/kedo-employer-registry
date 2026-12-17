"""Бизнес-правила реестра: численность группы, сегменты ME/L/LE, статус КЭДО, доверительные интервалы.

Правила совпадают с разделами 3.2–3.4 отчёта по этапу 1. Модуль не обращается к сети и не читает файлы,
поэтому его можно тестировать изолированно и переиспользовать в build.py, ноутбуке и сборе этапа 2.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

TARGET_THRESHOLD = 2_000
L_THRESHOLD = 5_000
LE_THRESHOLD = 10_000

STATUS_LABELS = {
    0: "0 — нет данных",
    1: "1 — интерес/выбор",
    2: "2 — внедрение/частично",
    3: "3 — используется масштабно",
}


@dataclass(frozen=True)
class Evidence:
    """Одно свидетельство КЭДО: к какому юрлицу относится и какой статус подтверждает."""

    inn: str
    status: int
    group_scope: bool = False  # True — публикация описывает всю группу, а не одно юрлицо
    is_plan: bool = False  # True — источник описывает план внедрения, а не фактический охват


def group_headcount(public: int | None, disclosed: Iterable[int]) -> tuple[int | None, str]:
    """Численность группы без двойного учёта.

    Берётся максимум из публичной консолидированной цифры и суммы раскрытых СЧР юрлиц периметра.
    Складывать эти величины нельзя: консолидированная численность уже включает юрлица.
    Если публичной цифры нет, сумма раскрытых СЧР — нижняя граница.
    """
    disclosed_sum = sum(disclosed)
    if public is not None:
        return max(public, disclosed_sum), "max(публичная; сумма СЧР)"
    if disclosed_sum > 0:
        return disclosed_sum, "сумма СЧР раскрытых юрлиц (нижняя граница)"
    return None, "нет данных"


def segment(headcount: int | None, lower_bound: bool = False, unit_type: str = "самостоятельная") -> str:
    """Сегмент по ТЗ: ME 2 000–4 999, L 5 000–9 999, LE ≥ 10 000.

    Граница относится к старшему сегменту. «Вне цели» — только самостоятельной компании с известной
    численностью ниже 2 000; дочерняя с несобранным периметром группы и нижняя граница ниже 2 000
    дают «не определён». Для LE пометка «по нижней границе» не нужна: у сегмента нет верхнего предела.
    """
    if headcount is None:
        return "не определён"
    if headcount < TARGET_THRESHOLD:
        if unit_type.startswith("дочерняя"):
            return f"не определён (дочерняя, группа не собрана; юрлицо {headcount})"
        if lower_bound:
            return f"не определён (≥{headcount})"
        return "вне цели (<2 000)"
    if headcount >= LE_THRESHOLD:
        return "LE"
    base = "L" if headcount >= L_THRESHOLD else "ME"
    return f"{base} (по нижней границе)" if lower_bound else base


def kedo_status(evidence: Iterable[Evidence], head_inn: str) -> int:
    """Статус КЭДО группы по её свидетельствам.

    Свидетельство по головной компании или по группе в целом даёт полный вес; по отдельной дочерней —
    не выше 2, потому что охват всей группы неизвестен. План внедрения тоже даёт не выше 2.
    """
    statuses = []
    for ev in evidence:
        status = ev.status
        if ev.is_plan or not (ev.inn == head_inn or ev.group_scope):
            status = min(status, 2)
        statuses.append(status)
    return max(statuses, default=0)


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95% доверительный интервал Вильсона для доли successes/total (устойчив при малых выборках)."""
    if total <= 0:
        raise ValueError("total должен быть положительным")
    p = successes / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def is_false_positive(text: str) -> bool:
    """Фильтр «КЭДО ≠ B2B-ЭДО и ≠ ЕСЭД»: упоминание ЭДО с контрагентами или ОРД статус КЭДО не даёт."""
    t = text.lower()
    b2b_markers = ("упд", "поставщик", "маркетплейс", "этрн", "юзэдо", "есэд", "счет-фактур", "счёт-фактур")
    kedo_markers = ("кэдо", "кадров")
    return any(m in t for m in b2b_markers) and not any(m in t for m in kedo_markers)
