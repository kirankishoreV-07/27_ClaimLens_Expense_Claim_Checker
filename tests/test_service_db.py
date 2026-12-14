"""Integration tests against PostgreSQL (skipped when no database is reachable).

They prove the data-layer claims: duplicates are blocked by the UNIQUE index, the daily meal cap is a
window function over all of an employee's bills, and a decision is never stored without its audit row.
"""

import pytest

from claimlens import db
from claimlens import repository as repo
from claimlens.service import ClaimError, process_claim

pytestmark = pytest.mark.skipif(not db.ping(), reason="PostgreSQL not reachable (run: docker compose up -d db)")


def _emp(conn, grade="E2"):
    return conn.execute(
        "SELECT employee_id FROM employees WHERE grade = %s ORDER BY employee_id LIMIT 1", (grade,)
    ).fetchone()["employee_id"]


def form(cid, emp, **kw):
    f = {
        "claim_id": cid,
        "employee_id": emp,
        "trip_purpose": "test",
        "trip_start": "2027-03-01",
        "trip_end": "2027-03-05",
        "submitted_on": "2027-03-08",
        "amount_claimed": 300,
        "category": "meal",
    }
    f.update(kw)
    return f


def meal_bill(bill_no, total, day="02/03/2027", vendor="Test Kitchen One"):
    return (
        f"{vendor}\nBill No: {bill_no}\nDate: {day}\nVeg Thali 1   {total:.2f}\n"
        f"GRAND TOTAL   Rs. {total:.2f}\nThank you"
    )


@pytest.fixture
def clean():
    ids = []
    yield ids
    with db.connection() as conn:
        conn.execute("DELETE FROM claims WHERE claim_id = ANY(%s)", (ids,))


def test_duplicate_blocked_by_unique_index(clean):
    with db.connection() as conn:
        emp = _emp(conn)
    clean += ["TEST-D1", "TEST-D2"]
    first = process_claim(form("TEST-D1", emp), meal_bill("DUP-777", 300), mode="regex")
    second = process_claim(form("TEST-D2", emp), meal_bill("DUP-777", 300), mode="regex")
    assert first["decision"] == "approve"
    assert (second["decision"], second["rule_id"]) == ("reject", "R1.4")
    assert "TEST-D1" in second["reason"]
    with db.connection() as conn:
        n = conn.execute("SELECT count(*) AS n FROM bills WHERE bill_no = 'DUP-777'").fetchone()["n"]
    assert n == 1  # the second bill was never stored


def test_daily_meal_cap_spans_claims_via_window_function(clean):
    with db.connection() as conn:
        emp = _emp(conn, "E1")
    clean += ["TEST-C1", "TEST-C2"]
    a = process_claim(form("TEST-C1", emp, amount_claimed=500), meal_bill("CAP-1", 500), mode="regex")
    b = process_claim(
        form("TEST-C2", emp, amount_claimed=400), meal_bill("CAP-2", 400, vendor="Test Kitchen Two"), mode="regex"
    )
    assert a["decision"] == "approve"
    assert (b["decision"], b["rule_id"]) == ("reject", "R3.1")  # 500 + 400 > 800 (E1 cap)


def test_decision_and_audit_written_together(clean):
    with db.connection() as conn:
        emp = _emp(conn)
    clean.append("TEST-A1")
    r = process_claim(form("TEST-A1", emp), meal_bill("AUD-1", 300), mode="regex")
    with db.connection() as conn:
        audit = conn.execute("SELECT detail FROM audit_log WHERE decision_id = %s", (r["decision_id"],)).fetchone()
        claim = conn.execute("SELECT status FROM claims WHERE claim_id = 'TEST-A1'").fetchone()
    assert audit["detail"]["trace"][-1]["rule"] == "R3.1" and claim["status"] == "decided"


def test_failure_mid_transaction_leaves_nothing(clean, monkeypatch):
    with db.connection() as conn:
        emp = _emp(conn)
    clean.append("TEST-X1")

    def boom(*a, **k):
        raise RuntimeError("simulated crash after the bill insert")

    monkeypatch.setattr(repo, "write_decision", boom)
    with pytest.raises(RuntimeError):
        process_claim(form("TEST-X1", emp), meal_bill("ATOM-1", 300), mode="regex")
    with db.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM claims WHERE claim_id='TEST-X1'").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM bills WHERE bill_no='ATOM-1'").fetchone()["n"] == 0


def test_hostile_input_is_data_not_sql(clean):
    with db.connection() as conn:
        emp = _emp(conn)
    cid = "TEST-Q1'; DROP TABLE bills; --"
    clean.append(cid)
    process_claim(form(cid, emp), meal_bill("SQLI-1", 300, vendor="Robert'); DROP TABLE claims;-- Cafe"), mode="regex")
    with db.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM bills").fetchone()["n"] > 50000


def test_unknown_employee_and_bad_form_are_clear_errors():
    with pytest.raises(ClaimError, match="unknown employee"):
        process_claim(form("TEST-E1", "EMP-999999"), meal_bill("E-1", 100), mode="regex")
    with pytest.raises(ClaimError, match="trip_end is before trip_start"):
        process_claim(form("TEST-E2", "EMP-1001", trip_end="2027-02-01"), meal_bill("E-2", 100), mode="regex")
