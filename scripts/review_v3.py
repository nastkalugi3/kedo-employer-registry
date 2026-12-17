"""Conservative stage-1 audit. Rebuild reviewed registry from the preserved v2 CSVs.

No network access or changes to v2/dashboard exports. Review decisions explicitly
refer to evidence IDs and are based on recorded excerpts, not a new web audit.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN = ROOT / "data" / "out"
OUT = ROOT / "data" / "review_v3"
AS_OF = date(2026, 12, 13)
# Excerpts reviewed in the existing evidence register. Preserve v2 values.
OVERRIDES = {
    "E01": (1, "План; не подтверждает фактическое внедрение."),
    "E05": (0, "Продукт для клиентов; собственный интерес или использование не доказаны."),
    "E06": (1, "Выбор решения дочерним обществом; не факт внедрения."),
    "E16": (1, "Выбор подрядчика; фактическое внедрение следует подтвердить отдельно."),
    "E18": (0, "Конфликт периметра: 2 232 в кейсе против СЧР 65; привязка требует сверки."),
}
GROUP_SCOPE = {"E01", "E04", "E08", "E10", "E11", "E13", "E14", "E16", "E17", "E22", "E24"}
CHILD_UNKNOWN = {"E06", "E07", "E27"}
LEGAL_CANDIDATE = {"E02", "E03", "E09", "E12", "E15", "E19", "E20", "E21", "E23", "E25", "E26", "E28", "E29"}
SCALE = {
    "E02": (10000, 98, "сеть Самбери; дата неизвестна"),
    "E03": (1000, "", "Магнит Маркет; более 1 000"),
    "E04": (39000, 86, "Лента; более 39 000, публикация 2024"),
    "E08": (193000, "", "РЖД; исторический показатель 2023"),
    "E09": (3800, "", "РЖДстрой; около 3 800, дата неизвестна"),
    "E10": (15, "", "Аэрофлот; электронный приём, не весь КЭДО"),
    "E13": (11000, 100, "Lamoda; 11 тыс. по публикации 2026"),
    "E14": (23500, 98, "Ашан; вторичный обзор 2026"),
    "E17": (3500, "", "ОТЭКО; более 3 500, план 7 000 исключён"),
}


def read(name: str) -> list[dict]:
    """Read a CSV of the v2 build into a list of row dicts."""
    with (IN / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(name: str, rows: list[dict]) -> None:
    """Write row dicts to the v3 review folder as UTF-8 CSV."""
    OUT.mkdir(exist_ok=True, parents=True)
    with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def inn_valid(s: str) -> bool:
    """Return True for a 10-digit legal-entity INN with a valid check digit."""
    return bool(re.fullmatch(r"\d{10}", s)) and sum(
        int(d) * c for d, c in zip(s, (2, 4, 10, 3, 5, 9, 4, 6, 8), strict=False)
    ) % 11 % 10 == int(s[-1])


def classify(hc: int | None, method: str, source: str, kind: str) -> tuple[str, str, str, str]:
    """Return threshold status, minimum size bin, plausible bin, headcount type."""
    if hc is None:
        return "не определено", "", "не определён", "нет данных"
    if "конфликт" in method:
        return "конфликт периметра", "", "не определён", "конфликт"
    if kind.startswith("дочерняя"):
        return "периметр не собран", "", "не определён", "численность юрлица, не группы"
    if "устарели" in method:
        return "устаревшая оценка", "ME" if hc >= 2000 else "", "не определён", "историческая нижняя граница"
    lower = any(t in (method + " " + source).lower() for t in ("нижняя граница", "более 850 тыс."))
    typ = (
        "нижняя граница"
        if lower
        else ("расчётная оценка" if "оценка:" in method else "опубликованная/реестровая величина")
    )
    if hc < 2000:
        return (
            ("не определено" if lower else "вне цели (по данным пилота)"),
            "",
            "не определён" if lower else "вне цели",
            typ,
        )
    m = "LE" if hc >= 10000 else "L" if hc >= 5000 else "ME"
    possible = ("L–LE" if m == "L" else "ME–LE") if lower and m != "LE" else m
    return "кандидат ≥2 000", m, possible, typ


def freshness(d: str) -> str:
    """Classify a publication date as recent (24 months), older or undated."""
    try:
        stamp = date.fromisoformat(d[:10])
        return "свежее 24 мес." if stamp >= date(2024, 12, 13) else "старше 24 мес."
    except ValueError:
        return "без даты"


def review() -> dict:
    """Rebuild the reviewed v3 registry from the v2 CSV files and return its metrics."""
    units, raw, evidence = read("units.csv"), read("legal_entities.csv"), read("evidence.csv")
    legal = [r for r in raw if "ошибка" not in r["match_check"]]
    keys = {r["inn"]: r for r in legal}
    assert len(keys) == len(legal) and all(map(inn_valid, keys))
    assert len({r["unit_id"] for r in units}) == len(units)
    unit_ids = {r["unit_id"] for r in units}
    assert all(r["unit_id"] in unit_ids for r in legal + evidence)
    by_group, by_legal = defaultdict(list), defaultdict(list)
    ev_out = []
    for r in evidence:
        eid = r["ev_id"]
        status, note = OVERRIDES.get(
            eid, (int(r["status"]), "Сохранено по исходному фрагменту; не новая проверка URL.")
        )
        exact = eid in LEGAL_CANDIDATE and r["inn"] in keys and keys[r["inn"]]["unit_id"] == r["unit_id"]
        scope = (
            "кандидат связи с юрлицом"
            if exact
            else "группа / часть группы"
            if eid in GROUP_SCOPE
            else "дочернее без точного ИНН"
            if eid in CHILD_UNKNOWN
            else "не установлено / отклонено"
        )
        group_status = min(status, 2) if eid not in GROUP_SCOPE else status
        n, p, scale_note = SCALE.get(eid, ("", "", ""))
        row = dict(
            r,
            status_reviewed=status,
            group_status_reviewed=group_status,
            evidence_scope=scope,
            legal_inn_candidate=r["inn"] if exact else "",
            date_quality=freshness(r["pub_date"]),
            reported_people=n,
            reported_pct=p,
            scale_note=scale_note,
            review_note=note,
        )
        ev_out.append(row)
        by_group[r["unit_id"]].append(row)
        if exact:
            by_legal[r["inn"]].append(row)
    legal_out = []
    for r in legal:
        ev = by_legal[r["inn"]]
        status = max((x["status_reviewed"] for x in ev), default=None)
        brand = "; ".join(
            sorted(
                {x["brand"] for x in ev if x["status_reviewed"] > 0 and x["brand"] not in ("", "не установлен", "—")}
            )
        )
        legal_out.append(
            dict(
                r,
                ownership_review="не подтверждён в v3; проверить контроль и дату",
                direct_evidence_status="" if status is None else status,
                direct_brand_candidate=brand,
                direct_evidence_ids="; ".join(x["ev_id"] for x in ev),
                attribution_note="кандидат по ИНН из исходной записи; проверить работодателя"
                if ev
                else "нет привязанного свидетельства; статус группы не наследуется",
            )
        )
    grouped = defaultdict(list)
    for r in legal:
        grouped[r["unit_id"]].append(r)
    unit_out = []
    for r in units:
        hc = int(r["hc_final"]) if r["hc_final"] else None
        scope, minimum, possible, typ = classify(hc, r["hc_method"], r["hc_public_src"], r["type"])
        ev = by_group[r["unit_id"]]
        st = max((e["group_status_reviewed"] for e in ev), default=0)
        dates = [e["date_quality"] for e in ev if e["group_status_reviewed"] == st and st > 0]
        date_flag = (
            "нет сигнала"
            if not dates
            else ("свежее свидетельство" if "свежее 24 мес." in dates else "историческое/без даты")
        )
        brands = "; ".join(
            sorted(
                {
                    e["brand"]
                    for e in ev
                    if e["group_status_reviewed"] > 0 and e["brand"] not in ("не установлен", "—", "")
                }
            )
        )
        rev = r["revenue_src"]
        rev_basis = (
            "нет данных"
            if not r["revenue_bln"]
            else "неконсолидированная сумма РСБУ"
            if "сумма РСБУ" in rev
            else "РСБУ головного юрлица"
            if "РСБУ головной" in rev
            else "консолидированная (указано в исходнике)"
            if "МСФО" in rev or "годовой отчёт" in rev
            else "оценка / проверить периметр"
        )
        src_year = re.search(r"20\d{2}", rev)
        current = [a for a in grouped[r["unit_id"]] if a["schr_year"] == "2025" and a["schr"]]
        unit_out.append(
            dict(
                r,
                target_v3=scope,
                segment_min=minimum,
                segment_v3=possible,
                hc_type_v3=typ,
                perimeter_v3="не подтверждён полный контроль и периметр",
                schr_2025_candidates_sum=sum(int(a["schr"]) for a in current) if current else "",
                schr_2025_n=len(current),
                revenue_basis=rev_basis,
                revenue_year_hint=src_year.group() if src_year and r["revenue_bln"] else "",
                kedo_status_v3=st,
                kedo_brand_v3=brands,
                kedo_recency=date_flag,
                evidence_ids="; ".join(e["ev_id"] for e in ev if e["group_status_reviewed"] > 0),
            )
        )
    target = [r for r in unit_out if r["target_v3"] == "кандидат ≥2 000"]
    legacy = [r for r in unit_out if r["in_target"] == "да"]

    def cohort(a):
        n = sum(int(r["hc_final"]) for r in a)
        active = [r for r in a if r["kedo_status_v3"] >= 2]
        mass = [r for r in a if r["kedo_status_v3"] == 3]
        return {
            "groups": len(a),
            "headcount_as_reported": n,
            "status_counts": dict(sorted(Counter(r["kedo_status_v3"] for r in a).items())),
            "status_2_3_groups": len(active),
            "status_2_3_share": len(active) / len(a),
            "headcount_in_status_2_3_groups": sum(int(r["hc_final"]) for r in active),
            "headcount_in_status_3_groups": sum(int(r["hc_final"]) for r in mass),
            "revenue_available": sum(bool(r["revenue_bln"]) for r in a),
            "segment_v3": dict(Counter(r["segment_v3"] for r in a)),
        }

    metrics = {
        "as_of": AS_OF.isoformat(),
        "groups": len(units),
        "legal_raw": len(raw),
        "legal_clean": len(legal),
        "inn_checksum_valid": sum(map(inn_valid, keys)),
        "okved_filled": sum(bool(r["okved"]) for r in legal),
        "schr_filled": sum(bool(r["schr"]) for r in legal),
        "schr_2025_filled": sum(r["schr_year"] == "2025" and bool(r["schr"]) for r in legal),
        "evidence_total": len(ev_out),
        "evidence_dated": sum(e["date_quality"] != "без даты" for e in ev_out),
        "legal_candidate_evidence_count": sum(bool(e["legal_inn_candidate"]) for e in ev_out),
        "legal_with_candidate_evidence": sum(bool(v) for v in by_legal.values()),
        "review_decisions": len(OVERRIDES),
        "legacy_cohort": cohort(legacy),
        "candidate_cohort_v3": cohort(target),
        "actual_employee_penetration": None,
        "note": "Исторические публикации разновременны; суммарный фактический охват не оценивается.",
    }
    write("units_v3.csv", unit_out)
    write("legal_v3.csv", legal_out)
    write("evidence_v3.csv", ev_out)
    (OUT / "metrics_v3.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    print(json.dumps(review(), ensure_ascii=False, indent=2))
