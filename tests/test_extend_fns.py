"""Tests for the frozen FNS extension and candidate-only semantics."""

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from extend_fns import DEFAULT_INPUT, build_queue, legal_segment, read_index, valid_inn


def test_boundaries():
    assert [legal_segment(x) for x in (1999, 2000, 4999, 5000, 9999, 10000)] == [
        "below_threshold",
        "ME",
        "ME",
        "L",
        "L",
        "LE",
    ]


def test_checksum_and_leading_zero():
    assert valid_inn("0278030985")
    assert not valid_inn("0278030984")
    assert not valid_inn("278030985")


def test_duplicate_rejected(tmp_path):
    p = tmp_path / "duplicate.csv"
    p.write_text("inn,name\n0278030985,a\n0278030985,b\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_index(p)


def test_frozen_queue(tmp_path):
    m = build_queue(DEFAULT_INPUT, tmp_path)
    assert m["legal_entities"] == m["unique_inn"] == 281
    assert m["segments"] == {"ME": 249, "L": 30, "LE": 2}
    assert m["existing_pilot"] == 5 and m["new_candidates"] == 276
    assert m["prior_owner_rows"] == 40
    with (tmp_path / "fns_review_queue.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert sum(r["review_state"] == "existing_pilot" for r in rows) == 5
    assert all(r["group_status"] == "unverified" and r["kedo_status"] == "not_assessed" for r in rows)
    assert m["confirmed_new_groups"] == m["confirmed_new_kedo_users"] == 0


def test_reproducibility(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    build_queue(DEFAULT_INPUT, a)
    build_queue(DEFAULT_INPUT, b)
    for name in ("fns_review_queue.csv", "queue_metrics.json"):
        assert (a / name).read_bytes() == (b / name).read_bytes()
