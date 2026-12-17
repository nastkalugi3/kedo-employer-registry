import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from affiliation_v34 import build_graph, candidate_path, run


def edge(id, child, parent, share="100", relation="ownership"):
    return dict(
        id=id,
        child_inn=child,
        parent_inn=parent,
        share_pct=share,
        relation=relation,
        evidence_level="secondary",
        source="https://example.org/evidence",
        checked_on="2026-12-13",
    )


def test_actual_chains(tmp_path):
    results = run(out=tmp_path / "paths.csv")
    indexed = {r["inn"]: r for r in results}
    assert len(indexed) == 590
    assert indexed["7701757507"]["observed_terminal_inn"] == "7708503727"
    assert indexed["9704161593"]["observed_terminal_inn"] == "3900019850"
    assert indexed["4400001172"]["observed_terminal_inn"] == "4401116480"
    assert all(not r["ultimate_control_verified"] and r["group_kpi_action"] == "none" for r in results)


def test_threshold_and_institution():
    graph = build_graph(
        [edge("a", "7701757507", "7708182801", "50"), edge("b", "7716511464", "7708503727", "", "institution_founder")]
    )
    assert candidate_path("7701757507", graph)["path_state"] == "no_observed_majority_edge"
    assert candidate_path("7716511464", graph)["path_state"] == "no_observed_majority_edge"


def test_cycle():
    graph = build_graph([edge("a", "7701757507", "7708182801"), edge("b", "7708182801", "7701757507")])
    result = candidate_path("7701757507", graph)
    assert result["path_state"] == "cycle" and not result["observed_terminal_inn"]


def test_conflicting_parents():
    graph = build_graph([edge("a", "7701757507", "7708182801"), edge("b", "7701757507", "7708503727")])
    assert candidate_path("7701757507", graph)["path_state"] == "conflicting_majority_owners"


def test_invalid_share():
    with pytest.raises(ValueError):
        build_graph([edge("a", "7701757507", "7708182801", "101")])


def test_deterministic(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    run(out=a)
    run(out=b)
    assert a.read_bytes() == b.read_bytes()
