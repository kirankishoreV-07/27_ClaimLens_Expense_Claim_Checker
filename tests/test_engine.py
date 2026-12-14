"""Policy rule checks: one test per rule and for the order of checks (POLICY.md section 8)."""

from datetime import date, time
from decimal import Decimal

import pytest

from claimlens.config import get_settings
from claimlens.extraction.schema import BillFields, Extraction
from claimlens.policy.engine import Facts, decide, load_policy

POLICY = load_policy(str(get_settings().policy_path))
FORM = {
    "claim_id": "T-1",
    "employee_id": "EMP-1001",
    "trip_start": "2026-11-01",
    "trip_end": "2026-11-05",
    "submitted_on": "2026-11-08",
    "amount_claimed": 500,
    "prior_approval_ref": None,
    "category": "meal",
}
GSTIN_OK = "27AAPFU0939F1ZV"


def ex(gstin_valid=False, flags=(), **kw) -> Extraction:
    base = dict(
        category="meal",
        vendor="Saffron Leaf Kitchen",
        bill_no="B100",
        bill_date=date(2026, 11, 2),
        total=Decimal("500"),
    )
    base.update(kw)
    return Extraction(fields=BillFields(**base), gstin_valid=gstin_valid, flags=list(flags))


def run(e: Extraction, grade="E2", facts=None, **form):
    d = decide({**FORM, **form}, grade, e, facts or Facts(), POLICY)
    return d.decision, d.rule_id


def test_meal_within_cap_is_approved_under_r31():
    assert run(ex(), facts=Facts(meal_day_total=Decimal("500"))) == ("approve", "R3.1")


@pytest.mark.parametrize("missing", ["vendor", "bill_no", "bill_date", "total"])
def test_r12_missing_core_field_needs_more_info(missing):
    assert run(ex(**{missing: None})) == ("needs_more_info", "R1.2")


def test_r12_conflicting_totals():
    assert run(ex(total=None, conflicting_totals=True)) == ("needs_more_info", "R1.2")


def test_r14_duplicate_rejected():
    dup = {"bill_id": 9, "claim_id": None, "employee_id": "EMP-2000"}
    assert run(ex(), facts=Facts(duplicate_of=dup)) == ("reject", "R1.4")


def test_r11_late_submission():
    assert run(ex(), submitted_on="2026-12-15") == ("reject", "R1.1")


def test_r11_boundary_30_days_is_allowed():
    assert run(ex(), submitted_on="2026-12-02", trip_end="2026-11-05")[0] == "approve"


def test_r13_outside_trip():
    assert run(ex(bill_date=date(2026, 11, 9))) == ("reject", "R1.3")


def test_r15_claim_exceeds_bill_total():
    assert run(ex(), amount_claimed=650) == ("reject", "R1.5")


def test_r32_alcohol_beats_cap():
    e = ex(alcohol_items=["Whisky 60ml"])
    assert run(e, facts=Facts(meal_day_total=Decimal("2000"))) == ("reject", "R3.2")


def test_r31_cap_uses_sql_day_total_and_grade():
    assert run(ex(), facts=Facts(meal_day_total=Decimal("950"))) == ("reject", "R3.1")
    assert run(ex(), grade="M1", facts=Facts(meal_day_total=Decimal("950"))) == ("approve", "R3.1")


@pytest.mark.parametrize(
    "t,expected",
    [
        (time(21, 0), "approve"),
        (time(5, 59), "approve"),
        (time(0, 30), "approve"),
        (time(20, 59), "reject"),
        (time(6, 0), "reject"),
        (time(14, 0), "reject"),
    ],
)
def test_r41_cab_time_window(t, expected):
    assert run(ex(category="cab", start_time=t)) == (expected, "R4.1")


def test_r41_airport_any_time_and_without_time():
    assert run(ex(category="cab", start_time=time(14, 0), airport_or_station=True)) == ("approve", "R4.1")
    assert run(ex(category="cab", airport_or_station=True)) == ("approve", "R4.1")


def test_r42_cab_without_time():
    assert run(ex(category="cab")) == ("needs_more_info", "R4.2")


def hotel(tariff, **kw):
    return ex(
        category="hotel",
        room_tariff_per_night=Decimal(tariff),
        nights=1,
        total=Decimal(tariff) * Decimal("1.12"),
        gstin=GSTIN_OK,
        gstin_valid=True,
        **kw,
    )


def test_r51_hotel_approval_threshold():
    assert run(hotel(4000), amount_claimed=1) == ("approve", "R5.1")
    assert run(hotel(4050), amount_claimed=1) == ("needs_more_info", "R5.1")
    assert run(hotel(4050), amount_claimed=1, prior_approval_ref="PA-1") == ("approve", "R5.1")


def test_r52_hard_cap_even_with_approval():
    assert run(hotel(9100), amount_claimed=1, prior_approval_ref="PA-1") == ("reject", "R5.2")


def test_r61_train_class_by_grade():
    t = dict(category="train", travel_class="1A", pnr="1234567890")
    assert run(ex(**t)) == ("reject", "R6.1")
    assert run(ex(**t), grade="M2") == ("approve", "R6.1")
    assert run(ex(**{**t, "travel_class": "2A"})) == ("approve", "R6.1")


def test_r62_train_without_pnr():
    assert run(ex(category="train", travel_class="3A")) == ("needs_more_info", "R6.2")


def test_r21_gstin_required_from_5000():
    big = dict(category="hotel", room_tariff_per_night=Decimal("2600"), nights=2, total=Decimal("5824"))
    assert run(ex(**big), amount_claimed=1) == ("needs_more_info", "R2.1")
    assert run(ex(gstin="27AAPFU0939F1ZX", **big), amount_claimed=1) == ("needs_more_info", "R2.1")
    assert run(ex(gstin=GSTIN_OK, gstin_valid=True, **big), amount_claimed=1) == ("approve", "R5.1")


def test_order_reject_before_needs_more_info():
    # daytime cab (R4.1 reject) on a high-value bill without GSTIN (R2.1) -> the reject wins
    e = ex(category="cab", start_time=time(10, 0), total=Decimal("6000"))
    assert run(e, amount_claimed=6000) == ("reject", "R4.1")


def test_review_flags_route_to_human_but_keep_decision():
    d = decide(FORM, "E2", ex(flags=["total_disagreement"]), Facts(meal_day_total=Decimal("500")), POLICY)
    assert (d.decision, d.route, d.review_reasons) == ("approve", "human_review", ["total_disagreement"])


def test_reason_is_one_line_and_cites_rule():
    d = decide(FORM, "E2", ex(), Facts(meal_day_total=Decimal("950")), POLICY)
    assert "\n" not in d.reason and "(R3.1)" in d.reason and len(d.reason) <= 400


def test_next_action_on_approve_is_reimburse_and_on_fail_is_the_rules():
    ok = decide(FORM, "E2", ex(), Facts(meal_day_total=Decimal("500")), POLICY)
    bad = decide(FORM, "E2", ex(), Facts(meal_day_total=Decimal("950")), POLICY)
    assert ok.next_action == "Reimburse the amount claimed."
    assert bad.next_action == POLICY.rules["R3.1"]["next_action"]
