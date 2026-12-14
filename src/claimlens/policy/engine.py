"""Policy engine: POLICY.md section 8 as code. Deterministic, no I/O.

Inputs: the claim form, the employee's grade, the verified Extraction, and cross-claim Facts that the
database computed (duplicate via the UNIQUE index, the day's meal total via a window function).
Output: Decision (decision, rule, one-line reason, next action, route, full check trace).
Thresholds come from policy/rules.yaml, so a policy change is a config edit + tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import yaml

from claimlens.extraction.schema import Extraction
from claimlens.extraction.verify import REVIEW_FLAGS

ENGINE_VERSION = "1.0.0"
APPROVE_ACTION = "Reimburse the amount claimed."
APPROVE_RULE = {"meal": "R3.1", "cab": "R4.1", "hotel": "R5.1", "train": "R6.1"}


@dataclass(frozen=True)
class Policy:
    version: str
    params: dict
    rules: dict[str, dict]  # rule_id -> {title, on_fail, text, next_action}

    @staticmethod
    def load(path: Path) -> Policy:
        spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        rules = {r["id"]: {**r, "text": " ".join(r["text"].split())} for r in spec["rules"]}
        return Policy(version=str(spec["version"]), params=spec["params"], rules=rules)


@lru_cache
def load_policy(path: str) -> Policy:
    return Policy.load(Path(path))


@dataclass
class Facts:
    """Cross-claim facts computed in SQL (see repository.py)."""

    duplicate_of: dict | None = None  # the existing bill row when the UNIQUE index rejected the insert
    meal_day_total: Decimal | None = None  # employee's meal total for the bill date INCLUDING this bill


@dataclass
class Decision:
    decision: str
    rule_id: str
    reason: str
    next_action: str
    route: str
    review_reasons: list[str]
    policy_version: str
    engine_version: str = ENGINE_VERSION
    trace: list[dict] = field(default_factory=list)


def _inr(x: Decimal | float | None) -> str:
    return "unknown" if x is None else f"Rs {Decimal(x):,.2f}"


def _in_window(t: time, start: str, end: str) -> bool:
    s, e = time.fromisoformat(start), time.fromisoformat(end)
    return t >= s or t <= e  # window wraps midnight (21:00 .. 05:59)


def decide(form: dict, grade: str, ex: Extraction, facts: Facts, policy: Policy) -> Decision:
    p, f = policy.params, ex.fields
    trace: list[dict] = []
    review = sorted({fl for fl in ex.flags if fl in REVIEW_FLAGS})

    def check(rule_id: str, failed: bool, detail: str) -> bool:
        trace.append({"rule": rule_id, "result": "fail" if failed else "pass", "detail": detail})
        return failed

    def out(decision: str, rule_id: str, reason: str) -> Decision:
        route = "human_review" if review else "auto"
        # a rule's next_action says what to do when it FAILS; an approval pays out
        nxt = APPROVE_ACTION if decision == "approve" else policy.rules[rule_id]["next_action"]
        if route == "human_review":
            nxt = f"Reviewer to confirm the flagged values ({', '.join(review)}), then: {nxt}"
        return Decision(
            decision,
            rule_id,
            reason[:400],
            nxt,
            route,
            review,
            policy.version,
            trace=trace,
        )

    def fail(rule_id: str, reason: str) -> Decision:
        return out(policy.rules[rule_id]["on_fail"], rule_id, reason)

    # 1. R1.2 complete bill
    missing = [
        n
        for n, v in (("vendor", f.vendor), ("bill date", f.bill_date), ("bill number", f.bill_no), ("total", f.total))
        if v is None
    ]
    if f.conflicting_totals:
        missing = ["a single total (two different totals printed)"] + [m for m in missing if m != "total"]
    if check("R1.2", bool(missing), "missing: " + ", ".join(missing) if missing else "complete"):
        return fail("R1.2", f"Bill is incomplete: {', '.join(missing)} not clearly shown (R1.2).")
    if f.category is None:
        review.append("category_unknown")
    cat = f.category or form.get("category") or "meal"
    bill_date: date = f.bill_date
    total = Decimal(f.total)

    # 2. R1.4 duplicate (UNIQUE index on vendor, bill no, date, amount)
    dup = facts.duplicate_of
    if check("R1.4", dup is not None, f"matches bill_id {dup['bill_id']}" if dup else "no match"):
        who = f"claim {dup['claim_id']}" if dup.get("claim_id") else f"a past reimbursed bill ({dup['employee_id']})"
        return fail(
            "R1.4",
            f"Duplicate of {who}: same vendor, bill no {f.bill_no}, date {bill_date} and amount {_inr(total)} (R1.4).",
        )

    # 3. R1.1 submission window
    age = (date.fromisoformat(str(form["submitted_on"])) - bill_date).days
    if check("R1.1", age > p["submission_window_days"], f"submitted {age} days after bill date"):
        return fail(
            "R1.1", f"Submitted {age} days after the bill date; the limit is {p['submission_window_days']} days (R1.1)."
        )

    # 4. R1.3 within trip
    ts, te = date.fromisoformat(str(form["trip_start"])), date.fromisoformat(str(form["trip_end"]))
    if check("R1.3", not (ts <= bill_date <= te), f"bill {bill_date}, trip {ts}..{te}"):
        return fail("R1.3", f"Bill date {bill_date} is outside the trip dates {ts} to {te} (R1.3).")

    # 5. R1.5 claim <= bill total
    claimed = Decimal(str(form["amount_claimed"]))
    if check("R1.5", claimed > total, f"claimed {claimed}, bill total {total}"):
        return fail("R1.5", f"Amount claimed {_inr(claimed)} exceeds the bill total {_inr(total)} (R1.5).")

    # 6. category limits
    if cat == "meal":
        if check("R3.2", bool(f.alcohol_items), ", ".join(f.alcohol_items) or "none"):
            return fail(
                "R3.2", f"Bill includes alcohol ({', '.join(f.alcohol_items)}), which is not reimbursable (R3.2)."
            )
        cap = Decimal(str(p["meal_daily_cap"][grade]))
        day_total = facts.meal_day_total if facts.meal_day_total is not None else total
        if check("R3.1", day_total > cap, f"day total {day_total} vs cap {cap}"):
            earlier = day_total - total
            extra = f" ({_inr(earlier)} already claimed that day)" if earlier > 0 else ""
            return fail(
                "R3.1",
                f"Meal spend on {bill_date} would be {_inr(day_total)}{extra}, above the {grade} "
                f"daily cap of {_inr(cap)} (R3.1).",
            )
    elif cat == "cab":
        if not f.airport_or_station and f.start_time is not None:
            ok = _in_window(f.start_time, p["cab_allowed_start"], p["cab_allowed_end"])
            if check("R4.1", not ok, f"ride started {f.start_time:%H:%M}, not an airport/station trip"):
                return fail(
                    "R4.1",
                    f"Local cab started at {f.start_time:%H:%M}, outside 21:00-05:59, and is not an "
                    f"airport or railway station trip (R4.1).",
                )
    elif cat == "hotel":
        tariff = f.room_tariff_per_night
        if tariff is None:
            nights = f.nights or 1
            tariff = (total / nights).quantize(Decimal("0.01"))
            review.append("tariff_estimated_from_total")
        if check("R5.2", tariff > p["hotel_hard_cap"], f"tariff {tariff}/night"):
            return fail(
                "R5.2",
                f"Room tariff {_inr(tariff)} per night is above the hard cap of {_inr(p['hotel_hard_cap'])} (R5.2).",
            )
    elif cat == "train":
        allowed = p["train_classes_allowed"][grade]
        if f.travel_class is None:
            review.append("travel_class_unreadable")
        elif check("R6.1", f.travel_class not in allowed, f"class {f.travel_class}, grade {grade}"):
            return fail(
                "R6.1", f"Class {f.travel_class} is above the {grade} entitlement ({'/'.join(allowed)}) (R6.1)."
            )

    # 7. category evidence
    if cat == "cab" and not f.airport_or_station:
        if check("R4.2", f.start_time is None, "pickup time not shown" if f.start_time is None else "time shown"):
            return fail(
                "R4.2",
                "Cab bill shows no pickup time and is not an airport/railway trip, so R4.1 cannot be checked (R4.2).",
            )
    if cat == "hotel":
        tariff = f.room_tariff_per_night or (total / (f.nights or 1))
        needs = tariff > p["hotel_approval_above"] and not form.get("prior_approval_ref")
        if check("R5.1", needs, f"tariff {tariff}, approval {form.get('prior_approval_ref') or 'none'}"):
            return fail(
                "R5.1",
                f"Room tariff {_inr(tariff)} per night is above {_inr(p['hotel_approval_above'])} "
                f"and the claim has no prior approval reference (R5.1).",
            )
    if cat == "train":
        if check("R6.2", not f.pnr, "PNR shown" if f.pnr else "no PNR"):
            return fail("R6.2", "Train ticket does not show a 10-digit PNR (R6.2).")

    # 8. R2.1 GSTIN on high-value bills
    needs_gst = total >= p["gstin_required_from"] and not ex.gstin_valid
    gst_detail = f"total {total}, GSTIN {f.gstin or 'none'} ({'valid' if ex.gstin_valid else 'invalid/missing'})"
    if check("R2.1", needs_gst, gst_detail):
        what = "missing" if not f.gstin else f"invalid ({f.gstin} fails the checksum)"
        return fail("R2.1", f"Bill total {_inr(total)} is Rs 5,000 or more and the vendor GSTIN is {what} (R2.1).")

    rule = APPROVE_RULE[cat]
    reasons = {
        "meal": f"Meal of {_inr(total)}; day total {_inr(facts.meal_day_total or total)} within the {grade} cap.",
        "cab": (
            "Airport/railway station trip."
            if f.airport_or_station
            else f"Ride started {f.start_time:%H:%M}, within 21:00-05:59."
            if f.start_time
            else "Cab allowed."
        ),
        "hotel": f"Room tariff {_inr(f.room_tariff_per_night)}/night"
        + (
            f" with prior approval {form.get('prior_approval_ref')}."
            if form.get("prior_approval_ref")
            else " within the Rs 4,000 limit."
        ),
        "train": f"Class {f.travel_class} within {grade} entitlement; PNR shown.",
    }
    trace.append({"rule": rule, "result": "pass", "detail": "all checks passed"})
    return out("approve", rule, f"{reasons[cat]} All policy checks passed ({rule}).")
