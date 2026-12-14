"""All SQL used by ClaimLens. Parameterised queries only, never string-formatted values.

Cross-claim policy facts (duplicates, the daily meal total) are computed HERE, in the database:
the unique index blocks duplicates, and a window function computes the per-employee per-day total.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from psycopg.types.json import Jsonb

# ---------------------------------------------------------------- query texts (also used by explain.py)
DEDUP_LOOKUP_SQL = """SELECT bill_id, claim_id, employee_id, expense_date, status, source
FROM bills WHERE vendor_norm = %s AND bill_no = %s AND expense_date = %s AND amount = %s"""

CAP_WINDOW_SQL = """SELECT bill_id, amount,
       SUM(amount) OVER (PARTITION BY employee_id, expense_date) AS day_total
FROM bills
WHERE employee_id = %s AND expense_date = %s AND category = 'meal'
  AND (status IN ('reimbursed', 'approved') OR bill_id = %s)"""

EMPLOYEE_RANGE_SQL = """SELECT expense_date, category, amount, status
FROM bills WHERE employee_id = %s AND expense_date BETWEEN %s AND %s ORDER BY expense_date"""

GSTIN_LOOKUP_SQL = """SELECT bill_id, employee_id, vendor, expense_date, amount
FROM bills WHERE extraction @> %s::jsonb"""

INSERT_BILL_SQL = """INSERT INTO bills (claim_id, employee_id, expense_date, vendor, vendor_norm, bill_no, amount,
                   category, status, source, extraction)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending', 'live', %s)
ON CONFLICT (vendor_norm, bill_no, expense_date, amount) DO NOTHING
RETURNING bill_id"""


def norm_vendor(vendor: str) -> str:
    """Must match the SQL expression used when loading history: lower(regexp_replace(v,'[^A-Za-z0-9]','','g'))."""
    return re.sub(r"[^a-z0-9]", "", vendor.lower())


# ---------------------------------------------------------------- reads
def employee(conn, employee_id: str) -> dict | None:
    return conn.execute(
        "SELECT employee_id, name, grade, home_city FROM employees WHERE employee_id = %s", (employee_id,)
    ).fetchone()


def policy_rules(conn, version: str) -> dict[str, dict]:
    rows = conn.execute(
        """SELECT rule_id, check_order, title, body, on_fail, next_action FROM policy_rules
           WHERE policy_version = %s ORDER BY check_order""",
        (version,),
    ).fetchall()
    return {r["rule_id"]: r for r in rows}


def search_rules(conn, version: str, query: str, limit: int = 3) -> list[dict]:
    """Full-text retrieval over rule texts (stemmed, ranked). Falls back to ILIKE when FTS finds nothing."""
    rows = conn.execute(
        """SELECT rule_id, title, body, ts_rank(search, q) AS rank
           FROM policy_rules, websearch_to_tsquery('english', %s) AS q
           WHERE policy_version = %s AND search @@ q ORDER BY rank DESC, check_order LIMIT %s""",
        (query, version, limit),
    ).fetchall()
    if rows:
        return rows
    return conn.execute(
        """SELECT rule_id, title, body, 0.0 AS rank FROM policy_rules
           WHERE policy_version = %s AND (title ILIKE %s OR body ILIKE %s) ORDER BY check_order LIMIT %s""",
        (version, f"%{query}%", f"%{query}%", limit),
    ).fetchall()


def find_duplicate(conn, vendor: str, bill_no: str, expense_date: date, amount: Decimal) -> dict | None:
    return conn.execute(DEDUP_LOOKUP_SQL, (norm_vendor(vendor), bill_no, expense_date, amount)).fetchone()


def meal_day_total(conn, employee_id: str, expense_date: date, current_bill_id: int) -> Decimal:
    rows = conn.execute(CAP_WINDOW_SQL, (employee_id, expense_date, current_bill_id)).fetchall()
    return rows[0]["day_total"] if rows else Decimal("0")


# ---------------------------------------------------------------- writes
def upsert_claim(conn, form: dict, bill_text: str, extraction: dict) -> None:
    """(Re)submit a claim. A resubmission replaces earlier live data for that claim id."""
    conn.execute("DELETE FROM claims WHERE claim_id = %s", (form["claim_id"],))
    conn.execute(
        """INSERT INTO claims (claim_id, employee_id, trip_purpose, trip_start, trip_end, submitted_on,
                               category_declared, amount_claimed, prior_approval_ref, bill_file, bill_text, extraction)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            form["claim_id"],
            form["employee_id"],
            form["trip_purpose"],
            form["trip_start"],
            form["trip_end"],
            form["submitted_on"],
            form.get("category"),
            form["amount_claimed"],
            form.get("prior_approval_ref"),
            form.get("bill_file", "bill.txt"),
            bill_text,
            Jsonb(extraction),
        ),
    )


def insert_bill(conn, claim_id: str, employee_id: str, f: dict) -> int | None:
    """Insert the live bill. Returns bill_id, or None when the UNIQUE index says it is a duplicate."""
    row = conn.execute(
        INSERT_BILL_SQL,
        (
            claim_id,
            employee_id,
            f["bill_date"],
            f["vendor"],
            norm_vendor(f["vendor"]),
            f["bill_no"],
            f["total"],
            f["category"],
            Jsonb({k: f.get(k) for k in ("gstin",) if f.get(k)}),
        ),
    ).fetchone()
    return row["bill_id"] if row else None


def set_bill_status(conn, bill_id: int, status: str) -> None:
    conn.execute("UPDATE bills SET status = %s WHERE bill_id = %s", (status, bill_id))


def write_decision(conn, claim_id: str, d: dict, audit_detail: dict) -> int:
    """Decision + audit row in the caller's transaction (all-or-nothing with the bill + claim rows)."""
    decision_id = conn.execute(
        """INSERT INTO decisions (claim_id, decision, rule_id, policy_version, reason, next_action, route,
                                 review_reasons, decided_by, engine_version, model)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING decision_id""",
        (
            claim_id,
            d["decision"],
            d["rule_id"],
            d["policy_version"],
            d["reason"],
            d["next_action"],
            d["route"],
            d["review_reasons"],
            d["decided_by"],
            d["engine_version"],
            d.get("model"),
        ),
    ).fetchone()["decision_id"]
    conn.execute(
        """INSERT INTO audit_log (claim_id, decision_id, event, actor, detail) VALUES (%s, %s, %s, %s, %s)""",
        (
            claim_id,
            decision_id,
            "decided" if d["decided_by"] == "engine" else "reviewed",
            d["decided_by"],
            Jsonb(audit_detail),
        ),
    )
    conn.execute(
        "UPDATE claims SET status = %s WHERE claim_id = %s",
        ("in_review" if d["route"] == "human_review" else "decided", claim_id),
    )
    return decision_id


def reset_live(conn) -> None:
    """Remove all live claims (and, via ON DELETE CASCADE, their bills, decisions and audit rows)."""
    conn.execute("DELETE FROM claims")
