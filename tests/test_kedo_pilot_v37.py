import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from kedo_pilot_v37 import BASE, budget, compare, load, select_sample  # noqa: E402 — после sys.path


def inputs():
    sample = select_sample(load(ROOT / "data/enrichment_v33/registry_v33.csv"))
    return sample, load(BASE / "search_log.csv")


def test_reproducible_stratification():
    sample, _ = inputs()
    assert [r["inn"] for r in sample] == [
        "2130006695",
        "5031042176",
        "7704450802",
        "7838017541",
        "2315476661",
        "6167128827",
        "7715215381",
        "8608063129",
    ]
    assert {r["stratum_size"] for r in sample} == {236, 29}


def test_all_channels_and_scope():
    sample, obs = inputs()
    summary = compare(sample, obs)
    assert len(summary) == 4 and sum(r["queries"] for r in summary) == 32
    assert sum(r["scope_cases"] for r in summary) == 2
    assert all(r["exact_entity_confirmed"] == 0 for r in summary)


def test_incomplete_or_duplicate_comparison():
    sample, obs = inputs()
    with pytest.raises(ValueError):
        compare(sample, obs[:-1])
    with pytest.raises(ValueError):
        compare(sample, obs + [obs[0]])


def test_requires_source_and_disallows_promotion():
    sample, obs = inputs()
    k = next(i for i, r in enumerate(obs) if r["outcome"] == "scope_case")
    altered = [dict(r) for r in obs]
    altered[k]["url"] = ""
    with pytest.raises(ValueError):
        compare(sample, altered)
    altered = [dict(r) for r in obs]
    altered[k]["approved_group_status"] = "2"
    with pytest.raises(ValueError):
        compare(sample, altered)


def test_budget_math():
    rs = budget()
    assert [r["active_hours"] for r in rs] == [309.5, 897.75, 3127.33]
    assert [r["free_quota_days_min"] for r in rs] == [2, 3, 4]
    assert [r["search_queries_budget"] for r in rs] == [6000, 9000, 12000]
    assert rs[1]["manual_legal_review_count"] == 4125
    assert rs[1]["machine_api_hours_est"] == 15.46
