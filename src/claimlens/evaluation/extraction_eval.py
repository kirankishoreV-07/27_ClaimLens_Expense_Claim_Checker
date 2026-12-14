"""Per-field extraction accuracy against generator ground truth (dev only while tuning).

uv run python -m claimlens.evaluation.extraction_eval --extractor regex|llm [--split dev]
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date, time
from decimal import Decimal

from claimlens.config import get_settings
from claimlens.extraction.repository_free import load_claim_inputs
from claimlens.repository import norm_vendor

FIELDS = [
    "category",
    "vendor",
    "bill_no",
    "bill_date",
    "total",
    "conflicting_totals",
    "gstin",
    "has_alcohol",
    "start_time",
    "airport_or_station",
    "room_tariff_per_night",
    "nights",
    "travel_class",
    "pnr",
]


def truth_view(t: dict) -> dict:
    cat = t["category"]
    out = {
        "category": cat,
        "vendor": norm_vendor(t["vendor"]) if t.get("vendor") else None,
        "bill_no": t.get("bill_no"),
        "bill_date": t.get("bill_date"),
        "total": Decimal(str(t["total"])).quantize(Decimal("0.01")) if t.get("total") is not None else None,
        "conflicting_totals": bool(t.get("total_ambiguous")),
        "gstin": t.get("gstin"),
        "has_alcohol": bool(t.get("has_alcohol")) if cat == "meal" else None,
    }
    if cat == "cab":
        out["start_time"] = t.get("bill_time")
        out["airport_or_station"] = bool(t.get("airport_or_station"))
    if cat == "hotel":
        out["room_tariff_per_night"] = Decimal(str(t["tariff_per_night"])).quantize(Decimal("0.01"))
        out["nights"] = t["nights"]
    if cat == "train":
        out["travel_class"] = t["travel_class"]
        out["pnr"] = t.get("pnr")
    return out


def pred_view(f, cat: str) -> dict:
    def iso(x):
        return x.isoformat() if isinstance(x, date) else x

    out = {
        "category": f.category,
        "vendor": norm_vendor(f.vendor) if f.vendor else None,
        "bill_no": f.bill_no,
        "bill_date": iso(f.bill_date),
        "total": f.total.quantize(Decimal("0.01")) if f.total is not None else None,
        "conflicting_totals": f.conflicting_totals,
        "gstin": f.gstin,
        "has_alcohol": bool(f.alcohol_items) if cat == "meal" else None,
    }
    if cat == "cab":
        out["start_time"] = f.start_time.strftime("%H:%M") if isinstance(f.start_time, time) else None
        out["airport_or_station"] = f.airport_or_station
    if cat == "hotel":
        out["room_tariff_per_night"] = (
            f.room_tariff_per_night.quantize(Decimal("0.01")) if f.room_tariff_per_night else None
        )
        out["nights"] = f.nights
    if cat == "train":
        out["travel_class"] = f.travel_class
        out["pnr"] = f.pnr
    return out


def run(split: str, extractor: str, verbose: bool) -> dict:
    from claimlens.extraction.pipeline import extract_bill

    s = get_settings()
    folder = "labels" if split == "dev" else "sealed"
    truths = {
        json.loads(ln)["claim_id"]: json.loads(ln) for ln in (s.data_dir / folder / f"{split}_truth.jsonl").open()
    }
    hits, totals = defaultdict(int), defaultdict(int)
    misses = []
    for form, text in load_claim_inputs(split):
        t = truth_view(truths[form["claim_id"]])
        ex = extract_bill(text, mode=extractor)
        p = pred_view(ex.fields, t["category"])
        for k, v in t.items():
            if k not in p:
                continue
            totals[k] += 1
            if p[k] == v:
                hits[k] += 1
            else:
                misses.append((form["claim_id"], k, v, p[k]))
    report = {k: f"{hits[k]}/{totals[k]} ({hits[k] / totals[k]:.0%})" for k in FIELDS if totals[k]}
    print(json.dumps(report, indent=1))
    if verbose:
        for m in misses:
            print("MISS", m)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev"])  # the sealed test set is never used for tuning
    ap.add_argument("--extractor", default="regex", choices=["regex", "llm"])
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    run(a.split, a.extractor, a.v)
