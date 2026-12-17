"""Independent checks of the conservative stage-1 audit overlay."""

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rows(name):
    with (ROOT / "data" / "review_v3" / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_review_reproducibility():
    p = ROOT / "data" / "review_v3"
    previous = {x.name: x.read_bytes() for x in p.glob("*")}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "review_v3.py")], check=True, capture_output=True)
    assert previous == {x.name: x.read_bytes() for x in p.glob("*")}


def test_review_target_and_segments():
    u = {r["unit_id"]: r for r in rows("units_v3.csv")}
    assert u["U10"]["target_v3"] == "устаревшая оценка"
    assert u["U13"]["segment_v3"] == "L–LE"
    assert u["U21"]["segment_v3"] == "ME–LE"
    assert u["U22"]["target_v3"] == "конфликт периметра"
    assert u["U24"]["target_v3"] == "периметр не собран"
    assert u["U06"]["segment_v3"] == "LE"


def test_no_evidence_inheritance():
    legal = rows("legal_v3.csv")
    evidence = {e["ev_id"]: e for e in rows("evidence_v3.csv")}
    assert len(legal) == len({r["inn"] for r in legal}) == 314
    direct = [r for r in legal if r["direct_evidence_ids"]]
    assert len(direct) == 13
    for r in legal:
        if r["direct_evidence_ids"]:
            for eid in r["direct_evidence_ids"].split("; "):
                assert evidence[eid]["legal_inn_candidate"] == r["inn"]
        else:
            assert not r["direct_evidence_status"] and not r["direct_brand_candidate"]
    for eid in ["E06", "E07", "E13", "E14", "E18", "E24", "E27"]:
        assert not evidence[eid]["legal_inn_candidate"]


def test_no_inflated_group_status_or_coverage():
    evidence = {e["ev_id"]: e for e in rows("evidence_v3.csv")}
    assert evidence["E02"]["group_status_reviewed"] == "2"
    assert evidence["E01"]["status_reviewed"] == "1"
    assert evidence["E05"]["group_status_reviewed"] == "0"
    assert evidence["E18"]["group_status_reviewed"] == "0"
    assert evidence["E01"]["reported_people"] == ""
    assert evidence["E17"]["reported_people"] == "3500"
    m = json.loads((ROOT / "data/review_v3/metrics_v3.json").read_text())
    assert m["actual_employee_penetration"] is None
    assert m["candidate_cohort_v3"]["groups"] == 18
    assert m["candidate_cohort_v3"]["status_2_3_groups"] == 11
    assert m["candidate_cohort_v3"]["headcount_as_reported"] == 2577160
    assert m["legacy_cohort"]["groups"] == 19
    assert m["okved_filled"] == 65
    assert m["legal_with_candidate_evidence"] == 13
