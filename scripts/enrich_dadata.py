"""Optional DaData adapter. Default is dry-run; explicit token and --live are required."""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from extend_fns import valid_inn

URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUEUE = ROOT / "data/enrichment_v32/reconciliation.csv"


def valid_ogrn(value):
    """Return True for a 13-digit OGRN with a valid check digit."""
    return (
        isinstance(value, str)
        and len(value) == 13
        and value.isascii()
        and value.isdigit()
        and int(value[:12]) % 11 % 10 == int(value[-1])
    )


def share_percent(share):
    """Normalize documented percent or fractional shares; fail closed on unknown values."""
    try:
        kind = share.get("type")
        if kind == "PERCENT":
            value = Decimal(str(share["value"]))
        elif kind == "DECIMAL":
            # The public reference does not explain the scale; require manual verification.
            return None
        elif kind == "FRACTION":
            value = Decimal(str(share["numerator"])) / Decimal(str(share["denominator"])) * 100
        else:
            return None
        return value if value.is_finite() and 0 <= value <= 100 else None
    except (AttributeError, ArithmeticError, KeyError, TypeError, InvalidOperation):
        return None


def normalize(inn, payload):
    """Select one exact legal HQ match; never infer missing ownership or copy personal founder data."""
    matches = [s.get("data") or {} for s in payload.get("suggestions", [])]
    matches = [
        d for d in matches if d.get("inn") == inn and d.get("type") == "LEGAL" and d.get("branch_type") == "MAIN"
    ]
    if len(matches) != 1 or not valid_ogrn(matches[0].get("ogrn")):
        return {"inn": inn, "state": "no_unique_valid_head_match"}
    d = matches[0]
    state = (d.get("state") or {}).get("status")
    adr = d.get("address") or {}
    finance = d.get("finance") or {}
    raw_founders = d.get("founders")
    founders = raw_founders if isinstance(raw_founders, list) and all(isinstance(f, dict) for f in raw_founders) else []
    # Only direct legal-person holdings; no personal identifiers or claims about ultimate control.
    edges, seen = [], set()
    if isinstance(founders, list):
        for f in founders:
            owner = f.get("inn") or ""
            value = share_percent(f.get("share") or {})
            if (
                f.get("type") != "LEGAL"
                or not valid_inn(owner)
                or owner == inn
                or f.get("invalidity")
                or owner in seen
                or value is None
            ):
                continue
            seen.add(owner)
            edges.append(
                {
                    "owner_inn": owner,
                    "share_pct": str(value),
                    "direct_majority_candidate": value > 50 and state == "ACTIVE",
                }
            )
    # Contradictory/duplicate records are not a basis for a majority claim.
    legal_owners = [f.get("inn") for f in founders or [] if f.get("type") == "LEGAL"]
    if len(legal_owners) != len(set(legal_owners)) or sum(Decimal(e["share_pct"]) for e in edges) > 100:
        for edge in edges:
            edge["direct_majority_candidate"] = False
    return {
        "inn": inn,
        "state": "matched",
        "ogrn": d["ogrn"],
        "okved": d.get("okved"),
        "region": (adr.get("data") or {}).get("region_with_type"),
        "address_invalidity": bool(adr.get("invalidity")),
        "legal_status": state,
        "provider_state_date_ms": (d.get("state") or {}).get("actuality_date"),
        "name": (d.get("name") or {}).get("full_with_opf"),
        "finance_year": finance.get("year"),
        "revenue_rub": finance.get("revenue"),
        "income_rub": finance.get("income"),
        "expense_rub": finance.get("expense"),
        "founders_state": "returned" if isinstance(founders, list) and founders else "not_available_or_empty",
        "owner_edges": edges,
        "ultimate_control": "unverified",
        "source": URL,
    }


def request(inn, token):
    """Query DaData findById/party for one INN with up to three attempts."""
    req = urllib.request.Request(
        URL,
        data=json.dumps({"query": inn, "count": 10, "branch_type": "MAIN", "type": "LEGAL"}).encode(),
        headers={"Authorization": "Token " + token, "Content-Type": "application/json", "Accept": "application/json"},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            if err.code in (401, 403, 429):  # stop; do not burn quota or retry bad credentials
                raise RuntimeError(f"API stopped: HTTP {err.code}") from None
            if err.code not in (500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(f"API error: HTTP {err.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise RuntimeError("API connection failed") from None
        time.sleep(2**attempt)


def select_queue(path, limit):
    """Read the INN queue, validate it and order incomplete pilot cards first."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    keys = [r["inn"] for r in rows]
    if len(set(keys)) != len(keys) or not all(valid_inn(k) for k in keys):
        raise ValueError("Invalid or duplicate queue INN")
    # Prioritize incomplete pilot cards, then candidates; stable order.
    return sorted(rows, key=lambda r: (r["scope"] != "pilot", bool(r["old_okved"]), r["inn"]))[:limit]


def main():
    """Command-line entry point: dry run by default, live requests only with --live and a local token."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    p.add_argument("--limit", type=int, default=40, help="Number of queued INNs; not a hard-coded pilot maximum")
    p.add_argument("--out", type=Path, default=ROOT / "data/enrichment_v32/api_results.jsonl")
    p.add_argument("--live", action="store_true")
    p.add_argument("--resume", action="store_true", help="Skip INNs already recorded in the output")
    args = p.parse_args()
    full_queue = select_queue(args.queue, None)
    if not 1 <= args.limit <= len(full_queue):
        p.error(f"limit must be 1..{len(full_queue)}")
    queue = full_queue[: args.limit]
    if not args.live:
        print(json.dumps({"mode": "dry_run", "selected": len(queue), "requests_sent": 0}, indent=2))
        return
    token = os.environ.get("DADATA_TOKEN")
    if not token:
        p.error("Set DADATA_TOKEN locally; no API requests sent")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    full_keys = {row["inn"] for row in full_queue}
    if args.out.exists():
        if not args.resume:
            p.error("Output exists; use --resume or choose a fresh --out path")
        with args.out.open(encoding="utf-8") as cached:
            for line in cached:
                record = json.loads(line)
                inn = record["inn"]
                if not valid_inn(inn) or inn in done:
                    raise ValueError("Invalid or duplicate INN in checkpoint")
                if inn not in full_keys:
                    raise ValueError("Checkpoint contains INN outside current queue")
                done.add(inn)
    total = len(queue)
    completed = sum(row["inn"] in done for row in queue)
    print(f"Progress: {completed}/{total}", flush=True)
    with args.out.open("a" if args.resume else "x", encoding="utf-8") as out:
        for row in queue:
            if row["inn"] in done:
                continue
            result = normalize(row["inn"], request(row["inn"], token))
            result["collected_utc"] = datetime.now(UTC).isoformat()
            out.write(json.dumps(result, ensure_ascii=False) + "\n")
            out.flush()
            completed += 1
            if completed % 25 == 0 or completed == total:
                print(f"Progress: {completed}/{total}", flush=True)
            time.sleep(1)
    print(f"Finished: {completed}/{total}. Results: {args.out}", flush=True)


if __name__ == "__main__":
    main()
