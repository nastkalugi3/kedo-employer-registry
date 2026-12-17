"""Reconcile observed ownership clusters without promoting them to confirmed groups.

Only legal-entity SChR 2025 is summed; corporate disclosures are a separate layer.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from affiliation_v34 import REGISTRY, load
from affiliation_v35 import BASE as AFF
from affiliation_v35 import write

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/perimeter_v36"


def reconcile(registry, priority, paths, units, observations, evidence):
    """Combine priority entities, ownership paths and sources into perimeter tables and a summary."""
    ix = {r["inn"]: r for r in registry}
    if len(ix) != len(registry):
        raise ValueError("duplicate INN")
    px = {r["inn"]: r for r in paths}
    if len(px) != len(paths) or set(px) != set(ix):
        raise ValueError("path coverage mismatch")
    selected = {
        r["inn"]
        for r in registry
        if r["scope"] == "candidate" and r["api_legal_status"] == "ACTIVE" and r["entity_segment_2025"] in ("L", "LE")
    }
    if len(priority) != len(selected) or {r["ИНН"] for r in priority} != selected:
        raise ValueError("priority coverage mismatch")
    heads = defaultdict(list)
    for r in units:
        heads[r["head_inn"]].append(r["unit_id"])
    members = defaultdict(list)
    legal = []
    for r in sorted(priority, key=lambda r: r["ИНН"]):
        inn = r["ИНН"]
        p = px[inn]
        n = int(ix[inn]["fns_schr_2025"])
        if n != int(r["СЧР 2025"]):
            raise ValueError("SChR mismatch")
        terminal = p["observed_terminal_inn"] if p["path_state"] == "candidate_path" else ""
        if terminal:
            members[terminal].append((inn, n))
        legal.append(
            dict(
                inn=inn,
                name=ix[inn]["api_name"],
                schr_2025=n,
                entity_segment=ix[inn]["entity_segment_2025"],
                observed_terminal_inn=terminal,
                path_state=p["path_state"],
                existing_group_candidate="; ".join(heads.get(terminal, [])),
                control_verified=False,
                include_in_group_kpi=False,
                decision="candidate_cluster" if terminal else "unresolved_no_independence_assumption",
            )
        )
    obs = defaultdict(list)
    for r in observations:
        if r["terminal_inn"] not in members or not r["url"].startswith("https://") or int(r["value"]) <= 0:
            raise ValueError("invalid headcount observation")
        obs[r["terminal_inn"]].append(r)
    if len({r["id"] for r in observations}) != len(observations) or len({r["id"] for r in evidence}) != len(evidence):
        raise ValueError("duplicate evidence id")
    ev = defaultdict(list)
    for r in evidence:
        if (
            not r["url"].startswith("https://")
            or (r["terminal_inn"] and r["terminal_inn"] not in members)
            or (r["existing_unit_id"] and r["existing_unit_id"] not in {u["unit_id"] for u in units})
        ):
            raise ValueError("invalid evidence scope")
        if r["decision"] == "reject" and r["status_candidate"]:
            raise ValueError("rejected evidence cannot contribute status")
        if r["terminal_inn"]:
            ev[r["terminal_inn"]].append(r)
    clusters = []
    for t, vals in sorted(members.items()):
        if len(heads[t]) > 1:
            raise ValueError("ambiguous existing head")
        clusters.append(
            dict(
                observed_terminal_inn=t,
                member_inns="; ".join(i for i, _ in vals),
                legal_entities=len(vals),
                schr_2025_observed_sum=sum(n for _, n in vals),
                existing_unit_id="; ".join(heads[t]),
                headcount_evidence_ids="; ".join(r["id"] for r in obs[t]),
                kedo_evidence_ids="; ".join(r["id"] for r in ev[t]),
                approved_consolidated_staff="",
                approved_group_segment="",
                group_kpi_action="hold_existing_group_no_add" if heads[t] else "new_candidate_no_market_kpi",
            )
        )
    total = sum(r["schr_2025"] for r in legal)
    assigned = sum(r["schr_2025_observed_sum"] for r in clusters)
    n_assigned = sum(r["legal_entities"] for r in clusters)
    existing = sum(r["schr_2025_observed_sum"] for r in clusters if r["existing_unit_id"])
    summary = dict(
        priority_entities=len(legal),
        priority_schr_sum=total,
        entities_with_candidate_path=n_assigned,
        observed_terminal_nodes=len(clusters),
        observed_schr_sum=assigned,
        unresolved_entities=len(legal) - n_assigned,
        unresolved_schr_sum=total - assigned,
        existing_group_clusters=sum(bool(r["existing_unit_id"]) for r in clusters),
        existing_group_schr_not_added=existing,
        new_candidate_clusters=sum(not r["existing_unit_id"] for r in clusters),
        new_candidate_schr_sum=assigned - existing,
        approved_group_headcounts=0,
        headcount_observations=len(observations),
        kedo_observations=len(evidence),
        kedo_decisions=dict(sorted(Counter(r["decision"] for r in evidence).items())),
    )
    return legal, clusters, summary


def main():
    """Write the v3.6 perimeter, headcount and KEDO review tables."""
    legal, clusters, summary = reconcile(
        load(REGISTRY),
        load(AFF / "priority_review.csv"),
        load(AFF / "candidate_paths.csv"),
        load(ROOT / "data/review_v3/units_v3.csv"),
        load(BASE / "headcount_sources.csv"),
        load(BASE / "kedo_sources.csv"),
    )
    write(BASE / "legal_priority.csv", legal)
    write(BASE / "cluster_review.csv", clusters)
    (BASE / "metrics.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    main()
