"""Offline second-pass audit: rebuild saved snapshots; no API calls or live dashboard writes."""

import csv
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = [
    "build",
    "review_v3",
    "budget_v3",
    "extend_fns",
    "enrich_fns",
    "merge_dadata",
    "affiliation_v34",
    "affiliation_v35",
    "perimeter_v36",
    "kedo_pilot_v37",
]
# Historical export spreadsheets are deliberately not regenerated.
FILES = [
    "out/units.csv",
    "out/legal_entities.csv",
    "out/evidence.csv",
    "out/rejected.csv",
    "out/metrics.json",
    "review_v3/units_v3.csv",
    "review_v3/legal_v3.csv",
    "review_v3/evidence_v3.csv",
    "review_v3/metrics_v3.json",
    "review_v3/budget_v3.csv",
    "extension_v3/output/fns_review_queue.csv",
    "extension_v3/output/queue_metrics.json",
    "enrichment_v32/reconciliation.csv",
    "enrichment_v32/metrics.json",
    "enrichment_v33/registry_v33.csv",
    "enrichment_v33/active_candidates_v33.csv",
    "enrichment_v33/status_review_v33.csv",
    "enrichment_v33/metrics.json",
    "affiliation_v34/candidate_paths.csv",
    "affiliation_v35/ownership_edges.csv",
    "affiliation_v35/candidate_paths.csv",
    "affiliation_v35/priority_observed_clusters.csv",
    "perimeter_v36/legal_priority.csv",
    "perimeter_v36/cluster_review.csv",
    "perimeter_v36/metrics.json",
    "pilot_v37/sample.csv",
    "pilot_v37/comparison.csv",
    "pilot_v37/budget_v37.csv",
    "pilot_v37/metrics.json",
]


def read(name):
    """Read a CSV from the data folder into a list of row dicts."""
    with (ROOT / "data" / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def hashes():
    """Return SHA-256 of every audited output file."""
    return {f: hashlib.sha256((ROOT / "data" / f).read_bytes()).hexdigest() for f in FILES}


def check():
    """Assert the release invariants (590 INN, 469 ACTIVE, budget arithmetic) and return key counts."""
    a = read("enrichment_v33/registry_v33.csv")
    q = read("enrichment_v32/reconciliation.csv")
    active = read("enrichment_v33/active_candidates_v33.csv")
    review = read("enrichment_v33/status_review_v33.csv")
    p = read("perimeter_v36/legal_priority.csv")
    clusters = read("perimeter_v36/cluster_review.csv")
    log = read("pilot_v37/search_log.csv")
    budget = read("pilot_v37/budget_v37.csv")

    def keys(rs):
        return {r["inn"] for r in rs}

    assert len(a) == len(keys(a)) == 590 and keys(a) == keys(q)
    assert keys(active).isdisjoint(keys(review)) and keys(active) | keys(review) == keys(a)
    assert len(active) == 469 and len(review) == 121
    assert all(r["api_legal_status"] == "ACTIVE" and r["api_okved"] for r in active)
    assert all(r["group_kpi_action"] == "none" and r["ownership_state"] == "unverified" for r in a)
    assert len(p) == len(keys(p)) == 31 and sum(int(r["schr_2025"]) for r in p) == 229453
    assert sum(int(r["schr_2025_observed_sum"]) for r in clusters) == 89255
    assert sum(int(r["schr_2025_observed_sum"]) for r in clusters if r["existing_unit_id"]) == 8321
    assert all(not r["approved_consolidated_staff"] and not r["approved_group_segment"] for r in clusters)
    assert len(log) == len({(r["inn"], r["method"]) for r in log}) == 32
    assert all(r["exact_entity_confirmed"] == "False" and not r["approved_group_status"] for r in log)
    for r in budget:
        h = sum(
            float(r[k])
            for k in [
                "setup_hours",
                "supervision_hours",
                "kedo_search_review_hours",
                "legal_review_hours",
                "group_qa_hours",
                "report_hours",
            ]
        )
        assert math.isclose(h, float(r["active_hours"]), abs_tol=0.02) and math.ceil(h / 8) == int(r["person_days_8h"])
    return {
        "registry": len(a),
        "active": len(active),
        "review": len(review),
        "priority_schr_sum": 229453,
        "candidate_cluster_schr_sum": 89255,
        "existing_rzd_not_added": 8321,
        "comparison_queries": len(log),
        "group_headcounts_approved": 0,
        "actual_employee_penetration": None,
        "budget_hours": [float(r["active_hours"]) for r in budget],
    }


def main():
    """Re-run all offline stages, compare output hashes with the snapshot and write audit.json."""
    before = hashes()
    for stage in STAGES:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / f"{stage}.py")], cwd=ROOT, check=True, stdout=subprocess.DEVNULL
        )
        print(f"OK: {stage}", flush=True)
    after = hashes()
    changed = [f for f in FILES if before[f] != after[f]]
    print("Changed outputs:", changed)
    if changed:
        raise RuntimeError("Frozen snapshot reproduction differs")
    result = {
        "offline_stages": len(STAGES),
        "verified_outputs": len(FILES),
        "changed_outputs": changed,
        "checks": check(),
        "sha256": after,
        "limitations": [
            "Checks are not an independent external review",
            "No live API, raw FNS XML re-download or DataLens check",
            "No gold labels or measured human time",
        ],
    }
    out = ROOT / "data/audit_v38"
    out.mkdir(exist_ok=True)
    (out / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "sha256"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
