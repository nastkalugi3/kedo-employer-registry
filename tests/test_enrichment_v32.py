"""Offline regression tests for reconciliation and the documented DaData contract."""

import csv
import json
import sys
import urllib.error
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from enrich_dadata import normalize, request, select_queue, share_percent, valid_ogrn
from enrich_fns import OUT, reconcile, run


def test_frozen_reconciliation(tmp_path):
    # Use a filtered subset of the full FNS archive, not synthetic data.
    (tmp_path / "fns_matched_snapshot.csv").write_bytes((OUT / "fns_matched_snapshot.csv").read_bytes())
    m = run(out=tmp_path)
    assert m["unique_entities"] == 590
    assert m["snapshot_matches"] == 379
    assert m["pilot_matches"] == 103
    assert m["pilot_states"] == {"same_2025": 48, "new_2025": 55, "not_in_snapshot": 211}
    assert (tmp_path / "reconciliation.csv").read_bytes() == (OUT / "reconciliation.csv").read_bytes()
    with (tmp_path / "reconciliation.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert all(r["group_kpi_action"] == "none" for r in rows)
    assert all(r["ownership_state"] == "unverified" for r in rows)


def test_conflicting_year_preserved():
    p = {"0278030985": {"name": "test", "schr": "40", "schr_year": "2025", "revenue_bln": "5"}}
    f = {"0278030985": {"schr": "41", "schr_date": "31.12.2025", "income_bln": "6"}}
    r = reconcile(p, {}, f)[0]
    assert r["reconciliation"] == "conflict_2025"
    assert (r["old_schr"], r["fns_schr_2025"], r["old_revenue_bln"], r["fns_income_bln"]) == ("40", "41", "5", "6")


def test_missing_not_zero():
    r = reconcile({"0278030985": {"name": "test", "schr": "40", "schr_year": "2021"}}, {}, {})[0]
    assert r["fns_schr_2025"] == "" and r["old_schr"] == "40" and r["reconciliation"] == "not_in_snapshot"


def fixture():
    return {
        "inn": "7719402047",
        "ogrn": "1157746078984",
        "type": "LEGAL",
        "branch_type": "MAIN",
        "state": {"status": "ACTIVE"},
        "okved": "72.19",
        "finance": {"year": 2025, "income": 120, "revenue": 100},
        "founders": [
            {"inn": "2540295024", "type": "LEGAL", "share": {"type": "PERCENT", "value": 100}},
            {"inn": "123456789012", "type": "PHYSICAL", "fio": "DO NOT STORE"},
        ],
    }


def test_exact_match_and_no_personal_data():
    d = fixture()
    branch = dict(d, branch_type="BRANCH")
    r = normalize(d["inn"], {"suggestions": [{"data": branch}, {"data": d}]})
    assert r["state"] == "matched" and r["revenue_rub"] == 100 and r["income_rub"] == 120
    assert r["owner_edges"] == [{"owner_inn": "2540295024", "share_pct": "100", "direct_majority_candidate": True}]
    assert r["ultimate_control"] == "unverified" and "DO NOT STORE" not in json.dumps(r)
    assert normalize(d["inn"], {"suggestions": [{"data": branch}]})["state"] == "no_unique_valid_head_match"
    assert normalize(d["inn"], {"suggestions": [{"data": d}, {"data": d}]})["state"] == "no_unique_valid_head_match"


def test_ogrn_checksum():
    assert valid_ogrn("1157746078984") and not valid_ogrn("1157746078985")


def test_share_types_and_threshold():
    assert share_percent({"type": "FRACTION", "numerator": 1, "denominator": 2}) == Decimal("50")
    assert share_percent({"type": "PERCENT", "value": "50.01"}) == Decimal("50.01")
    assert share_percent({"type": "DECIMAL", "value": "0.6"}) is None
    assert share_percent({"type": "PERCENT", "value": "NaN"}) is None
    assert share_percent({"type": "FRACTION", "numerator": 1, "denominator": 0}) is None
    d = fixture()
    d["founders"][0]["share"]["value"] = 50
    assert not normalize(d["inn"], {"suggestions": [{"data": d}]})["owner_edges"][0]["direct_majority_candidate"]


def test_missing_and_unreliable_founders():
    d = fixture()
    d["founders"] = None
    r = normalize(d["inn"], {"suggestions": [{"data": d}]})
    assert r["founders_state"] == "not_available_or_empty" and not r["owner_edges"]
    d = fixture()
    d["founders"][0]["invalidity"] = {"code": "FTS"}
    assert not normalize(d["inn"], {"suggestions": [{"data": d}]})["owner_edges"]
    d = fixture()
    d["founders"].append(d["founders"][0].copy())
    assert not normalize(d["inn"], {"suggestions": [{"data": d}]})["owner_edges"][0]["direct_majority_candidate"]
    d = fixture()
    d["state"]["status"] = "LIQUIDATED"
    assert not normalize(d["inn"], {"suggestions": [{"data": d}]})["owner_edges"][0]["direct_majority_candidate"]


def test_prioritized_dry_run_queue():
    rows = select_queue(OUT / "reconciliation.csv", 40)
    assert len(rows) == 40 and all(r["scope"] == "pilot" and not r["old_okved"] for r in rows)


@pytest.mark.parametrize("code", [401, 403, 429])
def test_stop_on_auth_or_quota(code):
    with patch("urllib.request.urlopen", side_effect=urllib.error.HTTPError("", code, "", {}, None)) as call:
        with pytest.raises(RuntimeError, match=str(code)):
            request("7719402047", "fake-token")
        assert call.call_count == 1
