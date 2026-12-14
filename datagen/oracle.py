"""Label oracle: applies POLICY.md to the *clean ground truth* of a generated claim.

It is deliberately written separately from the product's engine (src/claimlens/policy/engine.py)
and never sees rendered bill text. It is used only to double-check scenario labels.
"""

from __future__ import annotations

from datetime import date, time

import yaml

ORDER_NOTE = "POLICY.md section 8"


def load_params(path: str = "policy/rules.yaml") -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)["params"]


def _in_cab_window(hhmm: str) -> bool:
    h, m = map(int, hhmm.split(":"))
    t = time(h, m)
    return t >= time(21, 0) or t <= time(5, 59)


def label(form: dict, truth: dict, history: list[dict], p: dict) -> tuple[str, str]:
    cat = truth["category"]
    grade = form["grade"]
    # 1. R1.2 complete bill
    if not truth.get("vendor") or not truth.get("bill_no") or not truth.get("bill_date") or truth.get("total") is None:
        return "needs_more_info", "R1.2"
    bill_date = date.fromisoformat(truth["bill_date"])
    total = float(truth["total"])
    # 2. R1.4 duplicate (same vendor, bill no, date, amount anywhere in history)
    for h in history:
        if (
            h["vendor"].lower() == truth["vendor"].lower()
            and h["bill_no"] == truth["bill_no"]
            and h["expense_date"] == truth["bill_date"]
            and abs(float(h["amount"]) - total) < 0.005
        ):
            return "reject", "R1.4"
    # 3. R1.1 submission window
    if (date.fromisoformat(form["submitted_on"]) - bill_date).days > p["submission_window_days"]:
        return "reject", "R1.1"
    # 4. R1.3 within trip
    if not (date.fromisoformat(form["trip_start"]) <= bill_date <= date.fromisoformat(form["trip_end"])):
        return "reject", "R1.3"
    # 5. R1.5 claim <= bill total
    if float(form["amount_claimed"]) > total + 0.005:
        return "reject", "R1.5"
    # 6. category limits
    if cat == "meal":
        if truth.get("has_alcohol"):
            return "reject", "R3.2"
        same_day = sum(
            float(h["amount"])
            for h in history
            if h["employee_id"] == form["employee_id"]
            and h["category"] == "meal"
            and h["expense_date"] == truth["bill_date"]
        )
        if same_day + total > p["meal_daily_cap"][grade]:
            return "reject", "R3.1"
    elif cat == "cab":
        if not truth.get("airport_or_station") and truth.get("bill_time") and not _in_cab_window(truth["bill_time"]):
            return "reject", "R4.1"
    elif cat == "hotel":
        if truth["tariff_per_night"] > p["hotel_hard_cap"]:
            return "reject", "R5.2"
    elif cat == "train":
        if truth["travel_class"] not in p["train_classes_allowed"][grade]:
            return "reject", "R6.1"
    # 7. category evidence
    if cat == "cab" and not truth.get("airport_or_station") and not truth.get("bill_time"):
        return "needs_more_info", "R4.2"
    if cat == "hotel" and truth["tariff_per_night"] > p["hotel_approval_above"] and not form.get("prior_approval_ref"):
        return "needs_more_info", "R5.1"
    if cat == "train" and not truth.get("pnr"):
        return "needs_more_info", "R6.2"
    # 8. R2.1 GSTIN
    if total >= p["gstin_required_from"] and not (truth.get("gstin") and truth.get("gstin_valid")):
        return "needs_more_info", "R2.1"
    return "approve", {"meal": "R3.1", "cab": "R4.1", "hotel": "R5.1", "train": "R6.1"}[cat]
