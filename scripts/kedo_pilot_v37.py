"""Reproducible sample, manual search-log checks, and explicit cost scenarios.

Search results are human-reviewed snapshots, not a live search API benchmark.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/pilot_v37"
METHODS = ("general", "official", "vendor_industry", "vacancies")
OUTCOMES = {"no_relevant_result", "domain_unverified", "rejected", "scope_lead", "scope_case"}


def load(path):
    """Read a UTF-8 CSV file into a list of row dicts."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    """Write row dicts to a UTF-8 CSV file, keeping the column order of the first row."""
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def select_sample(registry):
    """Pick a fixed, reproducible sample of ACTIVE ME and L entities for the search comparison."""
    ids = [r["inn"] for r in registry]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate INN")
    out = []
    for seg in ("ME", "L"):
        pool = sorted(
            (
                r
                for r in registry
                if r["scope"] == "candidate" and r["api_legal_status"] == "ACTIVE" and r["entity_segment_2025"] == seg
            ),
            key=lambda r: r["inn"],
        )
        if len(pool) < 4:
            raise ValueError("insufficient stratum")
        for i in range(4):
            j = (2 * i + 1) * len(pool) // 8
            r = pool[j]
            out.append(
                dict(
                    inn=r["inn"],
                    name=r["api_name"],
                    segment=seg,
                    schr_2025=int(r["fns_schr_2025"]),
                    okved=r["api_okved"],
                    stratum_size=len(pool),
                    sorted_index_zero_based=j,
                )
            )
    return out


def compare(sample, observations):
    """Validate the 8 x 4 search log and summarise outcomes by search method."""
    expected = {(r["inn"], method) for r in sample for method in METHODS}
    actual = [(r["inn"], r["method"]) for r in observations]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("incomplete or duplicate comparison cells")
    for r in observations:
        if r["outcome"] not in OUTCOMES or not r["query"] or not r["checked_date"] or not r["limitation"]:
            raise ValueError("missing review metadata")
        if r["outcome"] in ("scope_case", "scope_lead", "rejected") and not r["url"].startswith("https://"):
            raise ValueError("evidence requires source")
        if r["outcome"] == "scope_case" and (not r["reported_scope"] or not r["brand"] or not r["publication"]):
            raise ValueError("incomplete case metadata")
        if r["exact_entity_confirmed"] != "False" or r["approved_group_status"]:
            raise ValueError("this pilot does not establish exact entity/group status")
    summary = []
    for method in METHODS:
        rs = [r for r in observations if r["method"] == method]
        count = Counter(r["outcome"] for r in rs)
        summary.append(
            dict(
                method=method,
                entities=len(rs),
                queries=len(rs),
                scope_cases=count["scope_case"],
                scope_leads=count["scope_lead"],
                rejected=count["rejected"],
                no_relevant_result=count["no_relevant_result"],
                domain_unverified=count["domain_unverified"],
                exact_entity_confirmed=0,
                active_minutes_measured="",
                precision_recall="not measurable without independent ground truth",
            )
        )
    return summary


def budget():
    """Return optimistic, base and risk labour scenarios (assumptions, not measured time)."""
    # Planning assumptions, not measured human labour. 550 response timestamps span 549 intervals.
    seconds_per_interval = 1111.15 / 549
    assumptions = [
        ("optimistic", 1500, 15000, 6, 0.05, 3, 24, 24, 100, 24),
        ("base", 2250, 27500, 10, 0.15, 5, 32, 40, 150, 32),
        ("risk", 3000, 40000, 15, 0.40, 8, 40, 64, 200, 40),
    ]
    rows = []
    for name, g, n_legal, m, share, lm, setup, supervision, extra, report in assumptions:
        search_hours = g * m / 60
        legal_review_count = math.ceil(n_legal * share)
        legal_hours = legal_review_count * lm / 60
        group_qa_count = math.ceil(g * 0.1) + extra
        group_qa_hours = group_qa_count * 12 / 60
        active = setup + supervision + search_hours + legal_hours + group_qa_hours + report
        rows.append(
            dict(
                scenario=name,
                groups=g,
                legal_candidates=n_legal,
                search_queries_budget=4 * g,
                group_active_min=m,
                manual_legal_review_share=share,
                manual_legal_review_count=legal_review_count,
                manual_legal_min=lm,
                setup_hours=setup,
                supervision_hours=supervision,
                kedo_search_review_hours=round(search_hours, 2),
                legal_review_hours=round(legal_hours, 2),
                independent_group_qa_count=group_qa_count,
                group_qa_hours=round(group_qa_hours, 2),
                report_hours=report,
                active_hours=round(active, 2),
                person_days_8h=math.ceil(active / 8),
                work_weeks_40h=round(active / 40, 2),
                machine_api_hours_est=round(n_legal * seconds_per_interval / 3600, 2),
                free_quota_days_min=math.ceil(n_legal / 10000),
                paid_ownership_api_rub_year=56000,
                search_cost_formula=f"{4 * g}/1000 * price_per_1000_requests",
                labour_cost_formula=f"{round(active, 2)} * hourly_rate",
                note=(
                    "Scenario only; legal-review share and human minutes not measured; ownership requests, retries, "
                    "waiting, reserve and additional sources may add cost. 4 search queries/group is starting "
                    "allowance, not a cap."
                ),
            )
        )
    return rows


def main():
    """Write the sample, comparison, budget and metrics of the v3.7 search pilot."""
    sample = select_sample(load(ROOT / "data/enrichment_v33/registry_v33.csv"))
    observations = load(BASE / "search_log.csv")
    comparison = compare(sample, observations)
    write(BASE / "sample.csv", sample)
    write(BASE / "comparison.csv", comparison)
    write(BASE / "budget_v37.csv", budget())
    metrics = dict(
        sample=len(sample),
        planned_queries=len(observations),
        additional_search_queries=12,
        explicit_page_opens=4,
        brand_scope_cases=len({r["inn"] for r in observations if r["outcome"] == "scope_case"}),
        exact_entity_confirmed=0,
        independent_truth_set=False,
        measured_human_time=False,
        group_kpi_changed=False,
    )
    (BASE / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False))


if __name__ == "__main__":
    main()
