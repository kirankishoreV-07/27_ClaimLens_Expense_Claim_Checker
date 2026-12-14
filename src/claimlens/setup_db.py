"""Create the schema, load policy + employees + 50k history, build indexes. Idempotent.

uv run claimlens setup            # schema, policy, employees, history, indexes, ANALYZE
uv run claimlens setup --reset    # drop everything first
"""

from __future__ import annotations

import csv
import logging
import time

import yaml

from claimlens import db
from claimlens.config import ROOT, get_settings

log = logging.getLogger(__name__)
SQL_DIR = ROOT / "db"
TABLES = ["audit_log", "decisions", "bills", "claims", "policy_rules", "employees"]


def run_sql_file(conn, name: str) -> None:
    conn.execute((SQL_DIR / name).read_text(encoding="utf-8"))


def load_policy(conn) -> str:
    """Upsert rule texts for the policy version in rules.yaml; returns the version."""
    spec = yaml.safe_load(get_settings().policy_path.read_text(encoding="utf-8"))
    version = str(spec["version"])
    with conn.cursor() as cur:
        for order, rule in enumerate(spec["rules"], start=1):
            cur.execute(
                """INSERT INTO policy_rules (policy_version, rule_id, check_order, title, body, on_fail, next_action)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (policy_version, rule_id) DO UPDATE
                     SET check_order = EXCLUDED.check_order, title = EXCLUDED.title, body = EXCLUDED.body,
                         on_fail = EXCLUDED.on_fail, next_action = EXCLUDED.next_action""",
                (
                    version,
                    rule["id"],
                    order,
                    rule["title"],
                    " ".join(rule["text"].split()),
                    rule["on_fail"],
                    rule["next_action"],
                ),
            )
    return version


def load_employees(conn) -> int:
    path = get_settings().data_dir / "generated" / "employees.csv"
    with path.open(encoding="utf-8") as fh, conn.cursor() as cur:
        rows = [(r["employee_id"], r["name"], r["grade"], r["home_city"]) for r in csv.DictReader(fh)]
        cur.executemany(
            """INSERT INTO employees (employee_id, name, grade, home_city) VALUES (%s, %s, %s, %s)
               ON CONFLICT (employee_id) DO UPDATE SET name = EXCLUDED.name, grade = EXCLUDED.grade,
                                                       home_city = EXCLUDED.home_city""",
            rows,
        )
    return len(rows)


def load_history(conn) -> int:
    """COPY the history CSV into a staging table, then insert into the partitioned bills table."""
    if conn.execute("SELECT count(*) AS n FROM bills WHERE source = 'history'").fetchone()["n"]:
        log.info("history already loaded; skipping")
        return 0
    path = get_settings().data_dir / "generated" / "history" / "claims_history.csv"
    conn.execute(
        """CREATE TEMP TABLE history_stage (employee_id text, expense_date date, vendor text, bill_no text,
                                            amount numeric(12,2), category text, gstin text) ON COMMIT DROP"""
    )
    with conn.cursor() as cur, path.open("rb") as fh:
        with cur.copy("COPY history_stage FROM STDIN WITH (FORMAT csv, HEADER true)") as copy:
            while chunk := fh.read(1 << 16):
                copy.write(chunk)
    n = conn.execute(
        """INSERT INTO bills (claim_id, employee_id, expense_date, vendor, vendor_norm, bill_no, amount,
                              category, status, source, extraction)
           SELECT NULL, employee_id, expense_date, vendor, lower(regexp_replace(vendor, '[^A-Za-z0-9]', '', 'g')),
                  bill_no, amount, category, 'reimbursed', 'history',
                  CASE WHEN coalesce(gstin, '') = '' THEN '{}'::jsonb ELSE jsonb_build_object('gstin', gstin) END
           FROM history_stage"""
    ).rowcount
    return n


def setup(reset: bool = False, with_indexes: bool = True) -> None:
    t0 = time.perf_counter()
    with db.connection() as conn:
        if reset:
            conn.execute("DROP TABLE IF EXISTS " + ", ".join(TABLES) + " CASCADE")
        run_sql_file(conn, "schema.sql")
        version = load_policy(conn)
        n_emp = load_employees(conn)
        n_hist = load_history(conn)
        if with_indexes:
            run_sql_file(conn, "indexes.sql")
    with db.connection() as conn:  # VACUUM (sets the visibility map -> index-only scans) + fresh stats
        conn.autocommit = True
        conn.execute("VACUUM (ANALYZE) bills, employees, policy_rules")
    log.info(
        "setup done in %.1fs: policy v%s, %d employees, %d history rows loaded",
        time.perf_counter() - t0,
        version,
        n_emp,
        n_hist,
    )
