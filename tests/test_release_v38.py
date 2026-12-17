"""Regression checks discovered during the release audit; all offline."""

import csv
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from enrich_dadata import main, normalize
from test_enrichment_v32 import fixture


def make_queue(tmp_path, n):
    p = tmp_path / "queue.csv"
    with p.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["inn", "scope", "old_okved"])
        for i in range(n):
            prefix = f"{i + 100000000:09d}"
            check = sum(int(c) * v for c, v in zip(prefix, [2, 4, 10, 3, 5, 9, 4, 6, 8], strict=True)) % 11 % 10
            w.writerow([prefix + str(check), "pilot", ""])
    return p


def test_malformed_founders_fail_closed():
    d = fixture()
    d["founders"] = {"unexpected": True}
    r = normalize(d["inn"], {"suggestions": [{"data": d}]})
    assert r["founders_state"] == "not_available_or_empty" and not r["owner_edges"]


def test_queue_can_exceed_pilot_limit(tmp_path, capsys):
    p = make_queue(tmp_path, 601)
    with patch.object(sys, "argv", ["enrich_dadata.py", "--queue", str(p), "--limit", "601"]):
        main()
    assert "601" in capsys.readouterr().out


def test_checkpoint_wrong_queue_stops_before_request(tmp_path, monkeypatch):
    p = make_queue(tmp_path, 1)
    out = tmp_path / "cache.jsonl"
    out.write_text('{"inn":"7719402047"}\n')
    monkeypatch.setenv("DADATA_TOKEN", "test-only")
    with (
        patch.object(
            sys,
            "argv",
            ["enrich_dadata.py", "--queue", str(p), "--out", str(out), "--limit", "1", "--live", "--resume"],
        ),
        patch("enrich_dadata.request") as req,
    ):
        with pytest.raises(ValueError, match="outside current queue"):
            main()
        req.assert_not_called()


def test_progress_and_resume_without_network(tmp_path, monkeypatch, capsys):
    p = make_queue(tmp_path, 2)
    out = tmp_path / "cache.jsonl"
    monkeypatch.setenv("DADATA_TOKEN", "test-only")
    with (
        patch.object(
            sys,
            "argv",
            ["enrich_dadata.py", "--queue", str(p), "--out", str(out), "--limit", "2", "--live", "--resume"],
        ),
        patch("enrich_dadata.request", return_value={"suggestions": []}) as req,
        patch("enrich_dadata.time.sleep"),
    ):
        main()
        main()
        assert req.call_count == 2
    assert len(out.read_text().splitlines()) == 2
    assert "Finished: 2/2" in capsys.readouterr().out
