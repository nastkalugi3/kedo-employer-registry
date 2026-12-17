import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from perimeter_v36 import AFF, BASE, REGISTRY, ROOT, load, reconcile


def inputs():
    return [
        load(REGISTRY),
        load(AFF / "priority_review.csv"),
        load(AFF / "candidate_paths.csv"),
        load(ROOT / "data/review_v3/units_v3.csv"),
        load(BASE / "headcount_sources.csv"),
        load(BASE / "kedo_sources.csv"),
    ]


def test_exact_partition():
    legal, clusters, m = reconcile(*inputs())
    assert (
        m["priority_entities"],
        m["observed_terminal_nodes"],
        m["entities_with_candidate_path"],
        m["unresolved_entities"],
    ) == (31, 11, 12, 19)
    assert m["priority_schr_sum"] == m["observed_schr_sum"] + m["unresolved_schr_sum"] == 229453
    assert len({r["inn"] for r in legal}) == 31


def test_mercury_dedup_and_existing_rzd():
    _, c, m = reconcile(*inputs())
    by = {r["observed_terminal_inn"]: r for r in c}
    assert by["9703127582"]["legal_entities"] == 2
    assert by["9703127582"]["schr_2025_observed_sum"] == 18857
    assert by["7708503727"]["existing_unit_id"] == "U08"
    assert m["existing_group_schr_not_added"] == 8321


def test_no_automatic_approval():
    legal, c, m = reconcile(*inputs())
    assert all(not r["include_in_group_kpi"] for r in legal)
    assert all(r["approved_consolidated_staff"] == r["approved_group_segment"] == "" for r in c)
    assert m["approved_group_headcounts"] == 0


def test_duplicate_blocked():
    args = inputs()
    args[0].append(args[0][0])
    with pytest.raises(ValueError, match="duplicate INN"):
        reconcile(*args)


def test_missing_priority_blocked():
    args = inputs()
    args[1].pop()
    with pytest.raises(ValueError, match="priority coverage"):
        reconcile(*args)


def test_rejected_status_blocked():
    args = inputs()
    next(r for r in args[5] if r["decision"] == "reject")["status_candidate"] = "3"
    with pytest.raises(ValueError, match="rejected evidence"):
        reconcile(*args)
