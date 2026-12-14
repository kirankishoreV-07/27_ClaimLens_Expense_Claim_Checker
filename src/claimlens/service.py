"""Process one claim end to end. Everything after extraction happens in ONE database transaction:
claim row -> bill row (UNIQUE index catches duplicates) -> SQL cross-claim facts -> decision -> audit.
If any step fails, nothing is written (no decision without its audit record, and vice versa).
"""

from __future__ import annotations

import logging
from decimal import Decimal

from claimlens import db
from claimlens import repository as repo
from claimlens.config import get_settings
from claimlens.extraction.pipeline import extract_bill
from claimlens.extraction.schema import Extraction
from claimlens.policy.engine import Decision, Facts, decide, load_policy

log = logging.getLogger(__name__)


class ClaimError(ValueError):
    """Invalid claim input (shown to API clients as a 422 with this message)."""


REQUIRED_FORM = ("claim_id", "employee_id", "trip_purpose", "trip_start", "trip_end", "submitted_on", "amount_claimed")


def validate_form(form: dict) -> None:
    missing = [k for k in REQUIRED_FORM if form.get(k) in (None, "")]
    if missing:
        raise ClaimError(f"claim form is missing: {', '.join(missing)}")
    try:
        if Decimal(str(form["amount_claimed"])) <= 0:
            raise ClaimError("amount_claimed must be positive")
    except ArithmeticError as exc:
        raise ClaimError("amount_claimed must be a number") from exc
    if str(form["trip_end"]) < str(form["trip_start"]):
        raise ClaimError("trip_end is before trip_start")


def _bill_complete(ex: Extraction) -> bool:
    f = ex.fields
    return bool(
        f.vendor
        and repo.norm_vendor(f.vendor)
        and f.bill_no
        and len(f.bill_no) <= 40
        and f.bill_date
        and f.total is not None
        and f.total > 0
        and not f.conflicting_totals
    )


def process_claim(form: dict, bill_text: str, mode: str = "llm") -> dict:
    """mode: 'llm' (ClaimLens) or 'regex' (baseline B1). Returns the stored decision as a dict."""
    validate_form(form)
    if not bill_text or not bill_text.strip():
        raise ClaimError("bill has no readable text")
    ex = extract_bill(bill_text, mode=mode)
    policy = load_policy(str(get_settings().policy_path))

    with db.connection() as conn:  # single transaction
        emp = repo.employee(conn, form["employee_id"])
        if emp is None:
            raise ClaimError(f"unknown employee {form['employee_id']}")
        repo.upsert_claim(conn, form, bill_text, ex.model_dump(mode="json"))
        facts, bill_id, f = Facts(), None, ex.fields
        if _bill_complete(ex):
            bill = {
                "bill_date": f.bill_date,
                "vendor": f.vendor,
                "bill_no": f.bill_no,
                "total": f.total,
                "category": f.category or form.get("category") or "meal",
                "gstin": f.gstin,
            }
            bill_id = repo.insert_bill(conn, form["claim_id"], form["employee_id"], bill)
            if bill_id is None:
                facts.duplicate_of = repo.find_duplicate(conn, f.vendor, f.bill_no, f.bill_date, f.total)
            elif bill["category"] == "meal":
                facts.meal_day_total = repo.meal_day_total(conn, form["employee_id"], f.bill_date, bill_id)

        d: Decision = decide(form, emp["grade"], ex, facts, policy)
        if bill_id is not None:
            status = (
                "pending"
                if d.route == "human_review" or d.decision == "needs_more_info"
                else ("approved" if d.decision == "approve" else "rejected")
            )
            repo.set_bill_status(conn, bill_id, status)
        row = {
            "decision": d.decision,
            "rule_id": d.rule_id,
            "policy_version": d.policy_version,
            "reason": d.reason,
            "next_action": d.next_action,
            "route": d.route,
            "review_reasons": d.review_reasons,
            "decided_by": "engine",
            "engine_version": d.engine_version,
            "model": ex.source,
        }
        dup = (
            {k: (None if v is None else str(v)) for k, v in facts.duplicate_of.items()} if facts.duplicate_of else None
        )
        audit = {
            "trace": d.trace,
            "flags": ex.flags,
            "evidence": ex.evidence,
            "extraction_source": ex.source,
            "facts": {
                "duplicate_of": dup,
                "meal_day_total": None if facts.meal_day_total is None else str(facts.meal_day_total),
            },
        }
        decision_id = repo.write_decision(conn, form["claim_id"], row, audit)

    log.info("claim %s -> %s %s (%s)", form["claim_id"], d.decision, d.rule_id, d.route)
    return {
        "claim_id": form["claim_id"],
        "decision_id": decision_id,
        **row,
        "trace": d.trace,
        "extraction": ex.model_dump(mode="json"),
    }
