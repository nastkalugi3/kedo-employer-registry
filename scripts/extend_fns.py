"""Build a candidate queue from saved FNS data without promoting entities to groups."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data/extension_v3/input"
DEFAULT_OUTPUT = ROOT / "data/extension_v3/output"


def valid_inn(inn: str) -> bool:
    """Validate the checksum for a Russian legal entity's 10-digit INN."""
    return (
        len(inn) == 10
        and inn.isascii()
        and inn.isdigit()
        and (
            sum(int(x) * w for x, w in zip(inn[:9], (2, 4, 10, 3, 5, 9, 4, 6, 8), strict=True)) % 11 % 10 == int(inn[9])
        )
    )


def legal_segment(headcount: int) -> str:
    """Segment an individual legal entity, not the associated group."""
    if headcount < 2000:
        return "below_threshold"
    if headcount < 5000:
        return "ME"
    if headcount < 10000:
        return "L"
    return "LE"


def read_index(path: Path) -> dict[str, dict[str, str]]:
    """Load a CSV using string keys and fail on duplicate or invalid INNs."""
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            inn = row["inn"]
            if not valid_inn(inn) or inn in rows:
                raise ValueError(f"Invalid or repeated INN in {path.name}: {inn}")
            rows[inn] = row
    return rows


def build_queue(input_dir: Path, output_dir: Path) -> dict:
    """Join three frozen input snapshots and write a separate review queue."""
    target = read_index(input_dir / "fns_target.csv")
    owners = read_index(input_dir / "fns_sample40_founders.csv")
    pilot = read_index(input_dir / "pilot_inn.csv")
    if not owners.keys() <= target.keys():
        raise ValueError("Founder sample contains INNs outside the FNS target list")
    fields = [
        "inn",
        "name",
        "schr_2025",
        "schr_date",
        "income_bln_2025",
        "expense_bln_2025",
        "legal_segment",
        "existing_unit_id",
        "previous_owner_class",
        "previous_owner",
        "previous_owner_share_pct",
        "review_state",
        "group_status",
        "kedo_status",
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    overlap = []
    with (output_dir / "fns_review_queue.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for inn, row in target.items():
            count = int(row["schr"])
            segment = legal_segment(count)
            if segment == "below_threshold" or row["schr_date"] != "31.12.2025":
                raise ValueError(f"Unexpected threshold or reference date: {inn}")
            owner = owners.get(inn, {})
            if owner and int(owner["schr_2025"]) != count:
                raise ValueError(f"Conflicting headcounts: {inn}")
            prior = pilot.get(inn, {})
            if prior:
                overlap.append(inn)
            counts[segment] += 1
            writer.writerow(
                dict(
                    inn=inn,
                    name=row["name"],
                    schr_2025=count,
                    schr_date=row["schr_date"],
                    income_bln_2025=row["income_bln"],
                    expense_bln_2025=row["expense_bln"],
                    legal_segment=segment,
                    existing_unit_id=prior.get("unit_id", ""),
                    previous_owner_class=owner.get("class", ""),
                    previous_owner=owner.get("top_owner", ""),
                    previous_owner_share_pct=owner.get("owner_share_pct", ""),
                    review_state="existing_pilot" if prior else "pending_review",
                    group_status="unverified",
                    kedo_status="not_assessed",
                )
            )
    metrics = dict(
        legal_entities=len(target),
        unique_inn=len(target),
        segments=dict(counts),
        existing_pilot=len(overlap),
        overlap_inn=sorted(overlap),
        new_candidates=len(target) - len(overlap),
        prior_owner_rows=len(owners),
        confirmed_new_groups=0,
        confirmed_new_kedo_users=0,
    )
    (output_dir / "queue_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(json.dumps(build_queue(args.input, args.output), ensure_ascii=False, indent=2))
