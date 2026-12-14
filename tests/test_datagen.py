"""Tests for the data side: the label oracle and GSTIN generation."""

from datagen import oracle
from datagen.gstin import check_char, corrupt_gstin, random_gstin

P = oracle.load_params("policy/rules.yaml")
FORM = {
    "employee_id": "EMP-1",
    "grade": "E2",
    "submitted_on": "2026-11-10",
    "trip_start": "2026-11-01",
    "trip_end": "2026-11-05",
    "amount_claimed": 500.0,
    "prior_approval_ref": None,
}


def meal(**kw):
    t = {
        "category": "meal",
        "vendor": "Saffron Leaf Kitchen",
        "bill_no": "B1",
        "bill_date": "2026-11-02",
        "total": 500.0,
        "has_alcohol": False,
        "gstin": None,
        "gstin_valid": False,
    }
    t.update(kw)
    return t


def test_gstin_checksum_published_example():
    assert check_char("27AAPFU0939F1Z") == "V"


def test_random_gstin_valid_and_corrupt_differs():
    import random

    rng = random.Random(1)
    g = random_gstin(rng, "33")
    assert len(g) == 15 and check_char(g[:14]) == g[14]
    assert corrupt_gstin(rng, g)[14] != g[14]


def test_oracle_meal_ok_and_cap_with_history():
    assert oracle.label(FORM, meal(), [], P) == ("approve", "R3.1")
    hist = [
        {
            "employee_id": "EMP-1",
            "category": "meal",
            "expense_date": "2026-11-02",
            "amount": 350.0,
            "vendor": "X",
            "bill_no": "Z",
        }
    ]
    assert oracle.label(FORM, meal(), hist, P) == ("reject", "R3.1")


def test_oracle_order_missing_beats_everything():
    assert oracle.label(FORM, meal(total=None, has_alcohol=True), [], P) == ("needs_more_info", "R1.2")


def test_oracle_duplicate_and_late():
    dup = [
        {
            "employee_id": "EMP-9",
            "category": "meal",
            "expense_date": "2026-11-02",
            "amount": 500.0,
            "vendor": "saffron leaf kitchen",
            "bill_no": "B1",
        }
    ]
    assert oracle.label(FORM, meal(), dup, P) == ("reject", "R1.4")
    late = {**FORM, "submitted_on": "2026-12-20"}
    assert oracle.label(late, meal(), [], P) == ("reject", "R1.1")
