"""Build candidate control paths from dated source-backed edges; never approve groups."""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

from extend_fns import valid_inn

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/affiliation_v34"
REGISTRY = ROOT / "data/enrichment_v33/registry_v33.csv"


def load(path):
    """Read a UTF-8 CSV file into a list of row dicts."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def build_graph(edges):
    """Only majority ownership is a candidate traversal edge; not institutional founders."""
    graph = defaultdict(list)
    ids = set()
    for e in edges:
        child, parent = e["child_inn"], e["parent_inn"]
        if e["id"] in ids or not valid_inn(child) or not valid_inn(parent) or child == parent:
            raise ValueError(f"Invalid edge: {e['id']}")
        ids.add(e["id"])
        if urlparse(e["source"]).scheme != "https" or not e["checked_on"] or not e["evidence_level"]:
            raise ValueError(f"Missing evidence: {e['id']}")
        if e["relation"] != "ownership":
            continue
        try:
            share = Decimal(e["share_pct"])
        except InvalidOperation as exc:
            raise ValueError(f"Invalid share: {e['id']}") from exc
        if not share.is_finite() or not 0 <= share <= 100:
            raise ValueError(f"Invalid share: {e['id']}")
        if share > 50:
            graph[child].append(e)
    return graph


def candidate_path(inn, graph):
    """Stop on cycles/conflicts; an observed terminal node is not an ultimate owner."""
    nodes, edges = [inn], []
    while True:
        links = graph.get(nodes[-1], [])
        if not links:
            state = "candidate_path" if edges else "no_observed_majority_edge"
            break
        parents = {e["parent_inn"] for e in links}
        if len(parents) != 1:
            state = "conflicting_majority_owners"
            break
        parent = next(iter(parents))
        if parent in nodes:
            state = "cycle"
            break
        nodes.append(parent)
        edges.extend(sorted(e["id"] for e in links))
    return dict(
        inn=inn,
        path=" -> ".join(nodes),
        edge_ids="; ".join(edges),
        observed_terminal_inn=nodes[-1] if state == "candidate_path" else "",
        path_state=state,
        ultimate_control_verified=False,
        group_kpi_action="none",
    )


def run(registry=REGISTRY, edges=BASE / "ownership_edges.csv", out=BASE / "candidate_paths.csv"):
    """Write a candidate control path for every registry INN; no ultimate owner is approved."""
    records = load(registry)
    graph = build_graph(load(edges))
    if len({r["inn"] for r in records}) != len(records):
        raise ValueError("Duplicate registry INN")
    rows = [
        dict(
            candidate_path(r["inn"], graph),
            api_legal_status=r["api_legal_status"],
            existing_unit_id=r["existing_unit_id"],
            scope=r["scope"],
        )
        for r in sorted(records, key=lambda x: x["inn"])
    ]
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--edges", type=Path, default=BASE / "ownership_edges.csv")
    parser.add_argument("--out", type=Path, default=BASE / "candidate_paths.csv")
    args = parser.parse_args()
    rows = run(args.registry, args.edges, args.out)
    print(
        f"{len(rows)} registry records; "
        f"{sum(r['path_state'] == 'candidate_path' for r in rows)} candidate paths; 0 approved ultimate owners"
    )
