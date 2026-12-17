import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from affiliation_v35 import BASE, OLD, REGISTRY, assemble, load, main


def inputs():
    return (
        load(BASE / "priority_review.csv"),
        load(BASE / "new_edges_review.csv"),
        load(OLD / "ownership_edges.csv"),
        load(REGISTRY),
    )


def test_coverage_and_categories():
    review, added, old, registry = inputs()
    assert len(review) == 31 and sum(int(r["СЧР 2025"]) for r in review) == 229453
    assert Counter(r["Класс найденной связи"] for r in review)["ЮЛ >50%"] == 12
    assert len(assemble(review, added, old, registry)) == 19


def test_missing_or_duplicate_review_fails():
    review, added, old, registry = inputs()
    for invalid in [review[:-1], review + [review[0]]]:
        with pytest.raises(ValueError):
            assemble(invalid, added, old, registry)


def test_non_majority_or_mismatched_parent_fails():
    review, added, old, registry = inputs()
    for field, value in [("Доля, %", "50"), ("ИНН владельца", "7708503727")]:
        bad = [dict(r) for r in added]
        bad[0][field] = value
        with pytest.raises(ValueError):
            assemble(review, bad, old, registry)


def test_observed_mercury_cluster_no_approval():
    paths, clusters = main()
    p = {r["inn"]: r for r in paths}
    c = {r["observed_terminal_inn"]: r for r in clusters}
    assert len(paths) == 590 and sum(r["path_state"] == "candidate_path" for r in paths) == 16
    assert p["7453261282"]["observed_terminal_inn"] == p["7451302600"]["observed_terminal_inn"] == "9703127582"
    assert c["9703127582"]["schr_2025_sum"] == 18857 and c["9703127582"]["legal_entities"] == 2
    assert len(clusters) == 11
    assert p["5003150437"]["path_state"] == "no_observed_majority_edge"
    assert p["7717798160"]["path_state"] == "no_observed_majority_edge"
    assert all(not r["ultimate_control_verified"] and r["group_kpi_action"] == "none" for r in paths)
