"""Build DataLens pilot marts from release v3.8, no network or modification of source."""

import argparse
import json
import zipfile
from pathlib import Path

import pandas as pd

SOURCES = ("units_v3.csv", "registry_v33.csv", "evidence_v3.csv", "legal_v3.csv", "kedo_sources.csv", "search_log.csv")
# ИНН, ОГРН и ID читаются как текст, чтобы не потерять ведущие нули.
DTYPES = {"inn": str, "head_inn": str, "api_ogrn": str, "legal_inn_candidate": str, "terminal_inn": str}


def read_sources(source):
    """Read the six v3.8 source tables from a release zip or from the project folder."""
    src = Path(source)
    tables = {}
    if src.is_dir():
        base = src / "data" if (src / "data").is_dir() else src
        for name in SOURCES:
            tables[name] = pd.read_csv(next(iter(sorted(base.rglob(name)))), dtype=DTYPES)
    else:
        with zipfile.ZipFile(src) as z:
            for name in SOURCES:
                member = next(n for n in z.namelist() if n.endswith("/" + name))
                tables[name] = pd.read_csv(z.open(member), dtype=DTYPES)
    return tables


def build(archive, out):
    """Build the six DL39 dashboard marts, write them as CSV to ``out`` and return control counts.

    ``archive`` is the release zip or the project folder; nothing is downloaded or modified.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    u, r, e, lg, n, p = read_sources(archive).values()
    assert u.unit_id.is_unique and r.inn.is_unique and lg.inn.is_unique
    assert set(lg.inn) <= set(r.inn) and set(e.unit_id) <= set(u.unit_id)
    g = u[
        [
            "unit_id",
            "name",
            "type",
            "head_inn",
            "industry",
            "region",
            "target_v3",
            "segment_v3",
            "hc_final",
            "hc_type_v3",
            "hc_method",
            "hc_public_src",
            "perimeter_v3",
            "revenue_bln",
            "revenue_basis",
            "revenue_year_hint",
            "revenue_src",
            "kedo_status_v3",
            "kedo_recency",
            "evidence_ids",
        ]
    ].copy()
    g.columns = [
        "group_id",
        "group_name",
        "group_type",
        "head_inn",
        "industry",
        "hq_region",
        "target_state",
        "segment",
        "staff_estimate",
        "staff_type",
        "staff_method",
        "staff_source",
        "perimeter_state",
        "revenue_bln",
        "revenue_basis",
        "revenue_year",
        "revenue_source",
        "status_code",
        "recency",
        "evidence_ids",
    ]
    g["target_flag"] = (g.target_state == "кандидат ≥2 000").astype(int)
    g["status_label"] = g.status_code.map(
        {0: "0 — нет данных", 1: "1 — интерес / выбор", 2: "2 — внедрение / частично", 3: "3 — масштабно"}
    )
    g["status_ge2"] = (g.status_code >= 2).astype(int)
    g["revenue_known"] = g.revenue_bln.notna().astype(int)
    g["staff_known"] = g.staff_estimate.notna().astype(int)
    g["cohort_version"] = "v3 (исторический срез)"
    # Brand rows carry evidence-level status, not automatically group status. No staff aggregation on bridge.
    b = (
        e[(e.status_reviewed > 0) & e.brand.notna() & (e.brand != "не установлен")]
        .groupby(["unit_id", "brand"], as_index=False)
        .agg(brand_status=("status_reviewed", "max"), brand_evidence_ids=("ev_id", lambda x: "; ".join(sorted(x))))
    )
    b = b.rename(columns={"unit_id": "group_id"})
    b = g.merge(b, on="group_id", how="left")
    b["brand"] = b.brand.fillna("Не установлен")
    b["brand_status"] = b.brand_status.fillna(0).astype(int)
    b["brand_signal"] = b.brand_status.map(
        {
            0: "Бренд не установлен",
            1: "Интерес / выбор",
            2: "Внедрение / частично",
            3: "Масштабно в периметре источника",
        }
    )
    r = r.merge(
        lg[["inn", "direct_evidence_status", "direct_brand_candidate", "direct_evidence_ids"]],
        on="inn",
        how="left",
        validate="one_to_one",
    )
    r["legal_name"] = r.api_name.fillna(r.name)
    r["region"] = r.api_region.fillna(r.old_region)
    r["legal_status"] = r.api_legal_status.fillna("UNKNOWN")
    r["segment"] = r.entity_segment_2025.fillna("не определён")
    r["active_flag"] = (r.legal_status == "ACTIVE").astype(int)
    r["schr_known"] = r.fns_schr_2025.notna().astype(int)
    r["okved_known"] = r.okved_combined.notna().astype(int)
    r["direct_signal_label"] = r.direct_evidence_status.map(
        {
            0: "0 — нет данных",
            1: "1 — кандидат интереса",
            2: "2 — кандидат внедрения",
            3: "3 — кандидат масштабного внедрения",
        }
    ).fillna("Нет привязанного свидетельства")
    r["membership_state"] = r.existing_unit_id.notna().map(
        {True: "Историческая связь — не подтверждена", False: "Не установлена"}
    )
    r["scope_label"] = r.scope.map({"pilot": "Исходный пилот", "candidate": "Новый кандидат"})
    r["direct_brand_candidate"] = r.direct_brand_candidate.fillna("Не установлен")
    legal = r[
        [
            "inn",
            "api_ogrn",
            "legal_name",
            "scope_label",
            "legal_status",
            "active_flag",
            "existing_unit_id",
            "membership_state",
            "okved_combined",
            "okved_known",
            "region",
            "fns_schr_2025",
            "schr_known",
            "segment",
            "old_revenue_bln",
            "old_revenue_year",
            "fns_income_bln",
            "direct_evidence_status",
            "direct_signal_label",
            "direct_brand_candidate",
            "direct_evidence_ids",
            "perimeter_action",
            "provider_state_date",
            "api_collected_utc",
            "api_source",
            "fns_source",
            "old_source",
        ]
    ]
    # Separate evidence tables preserve distinct review semantics.
    tables = {
        "DL39_groups": g,
        "DL39_group_brands": b,
        "DL39_legal": legal,
        "DL39_evidence_v3": e,
        "DL39_evidence_new": n,
        "DL39_search_log": p,
    }
    for name, d in tables.items():
        d.to_csv(out / (name + ".csv"), index=False, encoding="utf-8-sig", lineterminator="\n")
    t = g[g.target_flag == 1]
    active = legal[legal.active_flag == 1]
    bt = b[b.target_flag == 1]
    stats = {
        "group_rows": len(g),
        "target_groups": len(t),
        "target_status_ge2": int(t.status_ge2.sum()),
        "target_status_counts": {str(k): int(v) for k, v in t.status_code.value_counts().sort_index().items()},
        "target_revenue_known": int(t.revenue_known.sum()),
        "legal_rows": len(legal),
        "legal_active": len(active),
        "legal_status_counts": {str(k): int(v) for k, v in legal.legal_status.value_counts().items()},
        "active_okved_known": int(active.okved_known.sum()),
        "schr_2025_known": int(legal.schr_known.sum()),
        "group_brand_rows": len(b),
        "target_group_brand_rows": len(bt),
        "target_distinct_groups_bridge": int(bt.group_id.nunique()),
        "evidence_v3": len(e),
        "evidence_new": len(n),
        "actual_employee_penetration": None,
        "market_size": None,
    }
    assert (
        stats["target_groups"] == 18
        and stats["target_status_ge2"] == 11
        and stats["target_distinct_groups_bridge"] == 18
    )
    assert (
        stats["legal_rows"] == 590
        and stats["legal_active"] == 469
        and stats["active_okved_known"] == 469
        and stats["schr_2025_known"] == 379
    )
    assert b[["group_id", "brand"]].duplicated().sum() == 0
    assert legal.loc[legal.existing_unit_id.isna(), "membership_state"].eq("Не установлена").all()
    (out / "QA.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stats


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", help="release zip or project folder")
    p.add_argument("--out", default="data")
    a = p.parse_args()
    print(json.dumps(build(a.archive, a.out), ensure_ascii=False, indent=2))
