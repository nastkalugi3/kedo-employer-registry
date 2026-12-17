"""Reconcile a frozen legal-entity register with FNS staff data, without changing group KPIs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

from extend_fns import read_index

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/enrichment_v32"


def write_csv(path, rows):
    """Write row dicts to a UTF-8 CSV file, keeping the column order of the first row."""
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def extract_snapshot(archive: Path, keys: set[str], dest: Path):
    """Stream the full archive; retain only records needed by the two input lists."""
    found = {}
    with zipfile.ZipFile(archive) as z, z.open("fns_base.csv") as raw:
        for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig")):
            if row["inn"] not in keys:
                continue
            if row["inn"] in found:
                raise ValueError(f"Duplicate FNS INN: {row['inn']}")
            if row["schr_date"] != "31.12.2025" or not row["schr"].isdigit():
                raise ValueError(f"Unexpected FNS reference date/staff value: {row['inn']}")
            found[row["inn"]] = row
    write_csv(dest, [found[k] for k in sorted(found)])
    with archive.open("rb") as raw:
        checksum = hashlib.file_digest(raw, "sha256").hexdigest()
    return {"archive_sha256": checksum, "matched_rows": len(found)}


def reconcile(pilot, candidates, snapshot):
    """Keep old values, 2025 observations, discrepancies and distinct income/revenue fields."""
    rows = []
    for inn in sorted(pilot.keys() | candidates.keys()):
        p, c, f = pilot.get(inn, {}), candidates.get(inn, {}), snapshot.get(inn, {})
        if c and (not f or any(c[k] != f[k] for k in ("schr", "schr_date", "income_bln", "expense_bln"))):
            raise ValueError(f"FNS target snapshot mismatch: {inn}")
        old, year, new = p.get("schr", ""), p.get("schr_year", ""), f.get("schr", "")
        if not new:
            state = "not_in_snapshot"
        elif year == "2025" and old:
            state = "same_2025" if int(float(old)) == int(new) else "conflict_2025"
        elif p:
            state = "new_2025" if not old else "different_period"
        else:
            state = "candidate_2025"
        rows.append(
            dict(
                inn=inn,
                name=p.get("name") or c.get("name"),
                scope="pilot" if p else "candidate",
                existing_unit_id=p.get("unit_id", ""),
                old_schr=old,
                old_schr_year=year,
                fns_schr_2025=new,
                fns_date=f.get("schr_date", ""),
                reconciliation=state,
                fns_income_bln=f.get("income_bln", ""),
                fns_expense_bln=f.get("expense_bln", ""),
                old_revenue_bln=p.get("revenue_bln", ""),
                old_revenue_year=p.get("revenue_year", ""),
                old_okved=p.get("okved", ""),
                old_region=p.get("region", ""),
                old_source=p.get("source_url", ""),
                fns_source="https://drive.google.com/file/d/1ZcS3rpkpsz8IGy7FJlouKhk_EpJ7PlKn/view" if f else "",
                ownership_state="unverified",
                group_kpi_action="none",
            )
        )
    return rows


def run(archive=None, out=OUT):
    """Reconcile pilot and candidate INNs with the saved FNS snapshot and write the results."""
    out.mkdir(parents=True, exist_ok=True)
    pilot = read_index(ROOT / "data/review_v3/legal_v3.csv")
    candidates = read_index(ROOT / "data/extension_v3/input/fns_target.csv")
    path = out / "fns_matched_snapshot.csv"
    if archive:
        provenance = extract_snapshot(archive, pilot.keys() | candidates.keys(), path)
        (out / "snapshot_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    snapshot = read_index(path)
    rows = reconcile(pilot, candidates, snapshot)
    write_csv(out / "reconciliation.csv", rows)
    p = [r for r in rows if r["scope"] == "pilot"]
    stats = dict(
        unique_entities=len(rows),
        pilot=len(p),
        new_candidate=len(rows) - len(p),
        snapshot_matches=len(snapshot),
        pilot_matches=sum(bool(r["fns_schr_2025"]) for r in p),
        pilot_2025_before=sum(r["old_schr_year"] == "2025" and bool(r["old_schr"]) for r in p),
        pilot_states=dict(Counter(r["reconciliation"] for r in p)),
    )
    (out / "metrics.json").write_text(json.dumps(stats, indent=2) + "\n")
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Full FNS zip; omit to use included filtered snapshot")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    print(json.dumps(run(args.archive, args.out), indent=2))
