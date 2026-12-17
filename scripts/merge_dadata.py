"""Join frozen FNS reconciliation with real DaData responses; never infer ownership."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from enrich_dadata import valid_ogrn
from extend_fns import valid_inn

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUEUE = ROOT / "data/enrichment_v32/reconciliation.csv"
OUT = ROOT / "data/enrichment_v33"
STATUS_ACTION = {
    "ACTIVE": "active_candidate",
    "LIQUIDATED": "historical_review_egrul",
    "BANKRUPT": "manual_bankruptcy_review",
    "REORGANIZING": "manual_successor_review",
    "UNKNOWN": "manual_identity_review",
}


def load_index(records):
    """Index records by INN, rejecting invalid or repeated INNs."""
    result = {}
    for r in records:
        inn = r.get("inn")
        if not valid_inn(inn) or inn in result:
            raise ValueError(f"Invalid or repeated INN: {inn}")
        result[inn] = r
    return result


def merge(queue, responses):
    """Join the frozen INN queue with DaData responses without inferring ownership."""
    if set(queue) != set(responses):
        raise ValueError("Response keys differ from the frozen queue")
    result, ogrns = [], set()
    for inn, old in sorted(queue.items()):
        a = responses[inn]
        state = a.get("state")
        if state not in {"matched", "no_unique_valid_head_match"}:
            raise ValueError(f"Unrecognized match state: {inn}")
        if state == "matched":
            ogrn = a.get("ogrn")
            if not valid_ogrn(ogrn) or ogrn in ogrns:
                raise ValueError(f"Invalid or repeated OGRN: {inn}")
            ogrns.add(ogrn)
            status = a.get("legal_status") or "UNKNOWN"
            if status not in STATUS_ACTION:
                raise ValueError(f"Unrecognized legal status: {inn}")
        else:
            if any(a.get(k) for k in ("ogrn", "legal_status", "okved", "owner_edges")):
                raise ValueError(f"Unmatched record has asserted attributes: {inn}")
            ogrn, status = "", "UNKNOWN"
        old_code, new_code = old.get("old_okved") or "", a.get("okved") or ""
        if old_code and new_code and old_code != new_code:
            code_check = "same_normalized" if old_code.rstrip("0") == new_code.rstrip("0") else "review_changed_code"
        elif new_code:
            code_check = "same" if old_code else "new"
        else:
            code_check = "old_only" if old_code else "missing"
        # Do not silently overwrite old code if changed; both sources remain visible.
        action = STATUS_ACTION[status]
        staff = old.get("fns_schr_2025") or ""
        segment = (
            (
                "LE"
                if int(staff) >= 10000
                else "L"
                if int(staff) >= 5000
                else "ME"
                if int(staff) >= 2000
                else "below_2000"
            )
            if staff
            else ""
        )
        asof = a.get("provider_state_date_ms")
        result.append(
            dict(
                old,
                api_match=state,
                api_name=a.get("name") or "",
                api_ogrn=ogrn,
                api_okved=new_code,
                okved_combined=new_code or old_code,
                okved_check=code_check,
                api_region=a.get("region") or "",
                api_legal_status=status,
                provider_state_date=datetime.fromtimestamp(asof / 1000, tz=UTC).date().isoformat() if asof else "",
                api_collected_utc=a["collected_utc"],
                api_source=a.get("source") or "",
                api_finance_year=a.get("finance_year"),
                api_revenue_rub=a.get("revenue_rub"),
                api_founders_state=a.get("founders_state") or "not_matched",
                api_owner_edges_count=len(a.get("owner_edges") or []),
                entity_segment_2025=segment,
                perimeter_action=action,
                active_candidate=status == "ACTIVE",
                ownership_state="unverified",
                group_kpi_action="none",
            )
        )
    return result


def run(queue=DEFAULT_QUEUE, response=OUT / "api_results.jsonl", out=OUT):
    """Build registry v3.3 from the queue and saved DaData responses and write its CSV files."""
    with queue.open(encoding="utf-8-sig", newline="") as f:
        q = load_index(csv.DictReader(f))
    records = [json.loads(line) for line in response.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = merge(q, load_index(records))
    out.mkdir(parents=True, exist_ok=True)

    def save(name, rs):
        with (out / name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rs)

    save("registry_v33.csv", rows)
    save("active_candidates_v33.csv", [r for r in rows if r["active_candidate"]])
    save("status_review_v33.csv", [r for r in rows if not r["active_candidate"]])
    pilot = [r for r in rows if r["scope"] == "pilot"]
    active = [r for r in rows if r["active_candidate"]]
    candidates = [r for r in active if r["scope"] == "candidate"]
    stats = dict(
        total=len(rows),
        matched=sum(r["api_match"] == "matched" for r in rows),
        status=dict(Counter(r["api_legal_status"] for r in rows)),
        status_pilot=dict(Counter(r["api_legal_status"] for r in pilot)),
        status_new=dict(Counter(r["api_legal_status"] for r in rows if r["scope"] == "candidate")),
        ogrn=sum(bool(r["api_ogrn"]) for r in rows),
        api_okved=sum(bool(r["api_okved"]) for r in rows),
        pilot_old_okved=sum(bool(r["old_okved"]) for r in pilot),
        pilot_combined_okved=sum(bool(r["okved_combined"]) for r in pilot),
        active_api_okved=sum(bool(r["api_okved"]) for r in active),
        new_active_segments=dict(Counter(r["entity_segment_2025"] for r in candidates)),
        finance_rows=sum(r["api_revenue_rub"] is not None for r in rows),
        owner_edges=sum(r["api_owner_edges_count"] for r in rows),
        unmatched_inns=[r["inn"] for r in rows if r["api_match"] != "matched"],
    )
    (out / "metrics.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return stats


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    p.add_argument("--response", type=Path, default=OUT / "api_results.jsonl")
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    print(json.dumps(run(args.queue, args.response, args.out), ensure_ascii=False, indent=2))
