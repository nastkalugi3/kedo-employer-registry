"""Validate the L/LE review, extend observed ownership paths; never approve a group."""

from __future__ import annotations

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from affiliation_v34 import BASE as OLD
from affiliation_v34 import REGISTRY, build_graph, load, run
from extend_fns import valid_inn

BASE = Path(__file__).resolve().parents[1] / "data/affiliation_v35"


def urls_valid(value):
    """Return True if every " ; "-separated source URL is an absolute https link."""
    urls = value.split(" ; ")
    return bool(urls) and all(urlparse(u).scheme == "https" and urlparse(u).netloc for u in urls)


def write(path, rows):
    """Write row dicts to a UTF-8 CSV file, keeping the column order of the first row."""
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def assemble(review, additions, old_edges, registry):
    """Merge reviewed L/LE ownership edges with earlier ones after checking full cohort coverage."""
    expected = {
        r["inn"]: r
        for r in registry
        if r["scope"] == "candidate" and r["api_legal_status"] == "ACTIVE" and r["entity_segment_2025"] in ("L", "LE")
    }
    ix = {r["ИНН"]: r for r in review}
    if len(ix) != len(review) or set(ix) != set(expected):
        raise ValueError("Priority cohort not covered exactly")
    for inn, r in ix.items():
        if (
            not valid_inn(inn)
            or Decimal(r["СЧР 2025"]) != Decimal(expected[inn]["fns_schr_2025"])
            or r["Сегмент ЮЛ"] != expected[inn]["entity_segment_2025"]
            or not urls_valid(r["URL источников"])
        ):
            raise ValueError(f"Invalid priority review: {inn}")
    old_children = {r["child_inn"] for r in old_edges if r["relation"] == "ownership" and Decimal(r["share_pct"]) > 50}
    # Only precisely identified Russian legal owners with majority stakes enter the traversal graph.
    candidates = {inn for inn, r in ix.items() if r["Класс найденной связи"] == "ЮЛ >50%" and inn not in old_children}
    if (
        len({r["ИНН дочерней"] for r in additions}) != len(additions)
        or {r["ИНН дочерней"] for r in additions} != candidates
    ):
        raise ValueError("Edge coverage mismatch")
    edges = list(old_edges)
    for r in additions:
        child, parent = r["ИНН дочерней"], r["ИНН владельца"]
        p = ix[child]
        if (
            not valid_inn(parent)
            or parent != p["ИНН владельца ЮЛ"]
            or Decimal(r["Доля, %"]) != Decimal(p["Доля, % (если известна)"])
            or not urls_valid(r["Источник"])
        ):
            raise ValueError(f"Invalid link: {child}")
        edges.append(
            dict(
                id=r["ID"],
                child_inn=child,
                parent_inn=parent,
                share_pct=r["Доля, %"],
                relation="ownership",
                evidence_level="secondary_candidate",
                source=r["Источник"].split(" ; ")[0],
                checked_on="2026-12-13",
            )
        )
    build_graph(edges)
    return edges


def main(base=BASE):
    """Rebuild ownership edges, candidate paths and the observed-cluster summary for L/LE entities."""
    review = load(base / "priority_review.csv")
    additions = load(base / "new_edges_review.csv")
    registry = load(REGISTRY)
    edges = assemble(review, additions, load(OLD / "ownership_edges.csv"), registry)
    write(base / "ownership_edges.csv", edges)
    paths = run(registry=REGISTRY, edges=base / "ownership_edges.csv", out=base / "candidate_paths.csv")
    by_inn = {r["inn"]: r for r in paths}
    clusters = defaultdict(list)
    for r in review:
        p = by_inn[r["ИНН"]]
        if p["path_state"] == "candidate_path":
            clusters[p["observed_terminal_inn"]].append(r)
    # Observed terminal is not ultimate owner; sums are legal-entity SChR, not consolidated headcounts.
    rows = [
        dict(
            observed_terminal_inn=k,
            member_inns="; ".join(sorted(r["ИНН"] for r in v)),
            legal_entities=len(v),
            schr_2025_sum=sum(int(Decimal(r["СЧР 2025"])) for r in v),
            ultimate_control_verified=False,
            group_headcount_approved=False,
        )
        for k, v in sorted(clusters.items())
    ]
    write(base / "priority_observed_clusters.csv", rows)
    print(
        f"{len(review)} reviewed; {len(edges)} total evidence edges; "
        f"{sum(p['path_state'] == 'candidate_path' for p in paths)} candidate paths; "
        f"{len(rows)} observed terminals in L/LE; 0 approved ultimate owners"
    )
    return paths, rows


if __name__ == "__main__":
    main()
