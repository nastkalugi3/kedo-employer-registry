"""Integration regression tests on the completed real API run."""

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from merge_dadata import DEFAULT_QUEUE, OUT, load_index, merge, run


def test_real_run(tmp_path):
    m = run(out=tmp_path)
    assert (m["total"], m["matched"], m["ogrn"], m["api_okved"]) == (590, 585, 585, 571)
    assert m["status"] == {"ACTIVE": 469, "LIQUIDATED": 105, "BANKRUPT": 6, "REORGANIZING": 5, "UNKNOWN": 5}
    assert m["new_active_segments"] == {"ME": 236, "L": 29, "LE": 2}
    assert m["active_api_okved"] == 469 and m["pilot_combined_okved"] == 299
    assert m["finance_rows"] == m["owner_edges"] == 0
    for name in ["registry_v33.csv", "active_candidates_v33.csv", "status_review_v33.csv", "metrics.json"]:
        assert (tmp_path / name).read_bytes() == (OUT / name).read_bytes()


def test_perimeter_not_ownership():
    with (OUT / "registry_v33.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert all(r["ownership_state"] == "unverified" and r["group_kpi_action"] == "none" for r in rows)
    assert all((r["active_candidate"] == "True") == (r["api_legal_status"] == "ACTIVE") for r in rows)
    assert all(
        r["perimeter_action"] == "historical_review_egrul" for r in rows if r["api_legal_status"] == "LIQUIDATED"
    )


def test_reject_incomplete_and_duplicate():
    with DEFAULT_QUEUE.open(encoding="utf-8-sig") as f:
        q = load_index(csv.DictReader(f))
    a = [json.loads(line) for line in (OUT / "api_results.jsonl").read_text().splitlines()]
    with pytest.raises(ValueError, match="differ"):
        merge(q, load_index(a[:-1]))
    with pytest.raises(ValueError, match="repeated"):
        load_index(a + [a[0]])


def test_reject_invalid_ogrn():
    with DEFAULT_QUEUE.open(encoding="utf-8-sig") as f:
        q = load_index(csv.DictReader(f))
    a = load_index(json.loads(line) for line in (OUT / "api_results.jsonl").read_text().splitlines())
    k = next(k for k, r in a.items() if r["state"] == "matched")
    a[k]["ogrn"] = "000"
    with pytest.raises(ValueError, match="OGRN"):
        merge(q, a)
