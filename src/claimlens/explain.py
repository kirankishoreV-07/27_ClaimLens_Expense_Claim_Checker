"""Query-plan evidence: EXPLAIN ANALYZE for every index/partition claim, before and after.

    uv run claimlens explain      # writes docs/query_plans.md

"Before" runs inside a transaction that drops the index (or builds an unpartitioned copy) and is
rolled back, so the database is never left without its indexes. Timings are the median of 7 runs.
"""

from __future__ import annotations

import json
import statistics
from datetime import datetime

from claimlens import db
from claimlens.config import ROOT
from claimlens.repository import CAP_WINDOW_SQL, DEDUP_LOOKUP_SQL, EMPLOYEE_RANGE_SQL, GSTIN_LOOKUP_SQL

RUNS = 7
MONTH_REPORT_SQL = """SELECT category, count(*) AS bills, sum(amount) AS spend
FROM {table} WHERE expense_date >= %s AND expense_date < %s GROUP BY category"""


def _plan(conn, sql: str, params) -> tuple[str, float, dict]:
    text = "\n".join(r["QUERY PLAN"] for r in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params).fetchall())
    times = []
    root = None
    for _ in range(RUNS):
        j = conn.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, params).fetchone()["QUERY PLAN"]
        j = j if isinstance(j, list) else json.loads(j)
        times.append(j[0]["Execution Time"])
        root = j[0]["Plan"]
    return text, statistics.median(times), root


def _leaves(plan: dict) -> list[dict]:
    kids = plan.get("Plans", [])
    return [plan] if not kids else [leaf for k in kids for leaf in _leaves(k)]


def _summary(plan: dict) -> str:
    """e.g. 'Index Only Scan x1 (bills_2026_08)' or 'Seq Scan x37 partitions'."""
    from collections import Counter

    leaves = _leaves(plan)
    kinds = Counter(leaf["Node Type"] for leaf in leaves)
    parts = []
    for kind, n in kinds.most_common():
        rels = sorted({leaf.get("Relation Name", "") for leaf in leaves if leaf["Node Type"] == kind} - {""})
        where = rels[0] if len(rels) == 1 else f"{len(rels)} partitions" if rels else ""
        parts.append(f"{kind} x{n}" + (f" ({where})" if where else ""))
    return ", ".join(parts)


def _sample(conn) -> dict:
    """Real parameters taken from the loaded history (a busy employee, an existing bill, a GSTIN)."""
    bill = conn.execute(
        """SELECT vendor_norm, bill_no, expense_date, amount, employee_id FROM bills
           WHERE source = 'history' ORDER BY bill_no LIMIT 1 OFFSET 12345"""
    ).fetchone()
    meal = conn.execute(
        """SELECT employee_id, expense_date FROM bills WHERE category = 'meal' AND source = 'history'
           ORDER BY bill_no LIMIT 1 OFFSET 777"""
    ).fetchone()
    gstin = conn.execute(
        """SELECT extraction->>'gstin' AS g FROM bills WHERE extraction ? 'gstin' AND category = 'hotel'
           ORDER BY bill_no LIMIT 1 OFFSET 50"""
    ).fetchone()["g"]
    return {"bill": bill, "meal": meal, "gstin": gstin}


def main() -> None:
    sections = []
    summary = []
    with db.connection() as conn:
        s = _sample(conn)
        b, m = s["bill"], s["meal"]
        cases = [
            (
                "Q1 Duplicate check (runs on every claim)",
                "bills_dedup_uq",
                DEDUP_LOOKUP_SQL,
                (b["vendor_norm"], b["bill_no"], b["expense_date"], b["amount"]),
            ),
            (
                "Q2 Daily meal cap, window function (runs on every meal claim)",
                "bills_emp_date_idx",
                CAP_WINDOW_SQL,
                (m["employee_id"], m["expense_date"], -1),
            ),
            (
                "Q2b Employee timeline, date range (reviewer UI)",
                "bills_emp_date_idx",
                EMPLOYEE_RANGE_SQL,
                (b["employee_id"], "2026-01-01", "2026-06-30"),
            ),
            (
                "Q3 Vendor investigation by GSTIN (JSONB containment)",
                "bills_extraction_gin",
                GSTIN_LOOKUP_SQL,
                (json.dumps({"gstin": s["gstin"]}),),
            ),
        ]
        for title, index, sql, params in cases:
            with conn.transaction(force_rollback=True):
                conn.execute(f"DROP INDEX {index}")  # rolled back below
                before, t_before, p_before = _plan(conn, sql, params)
            after, t_after, p_after = _plan(conn, sql, params)
            summary.append((title, index, t_before, t_after, _summary(p_before), _summary(p_after)))
            sections.append(_section(title, index, sql, params, before, after, t_before, t_after))

        # Partition pruning: same monthly report on an unpartitioned copy vs the partitioned table.
        params = ("2026-03-01", "2026-04-01")
        with conn.transaction(force_rollback=True):
            conn.execute("CREATE TEMP TABLE bills_flat AS SELECT * FROM bills")
            conn.execute("ANALYZE bills_flat")
            before, t_before, p_before = _plan(conn, MONTH_REPORT_SQL.format(table="bills_flat"), params)
        after, t_after, p_after = _plan(conn, MONTH_REPORT_SQL.format(table="bills"), params)
        title = "Q4 Monthly spend report (partition pruning)"
        summary.append((title, "range partitions by month", t_before, t_after, _summary(p_before), _summary(p_after)))
        sections.append(
            _section(
                title,
                "PARTITION BY RANGE (expense_date)",
                MONTH_REPORT_SQL.format(table="bills"),
                params,
                before,
                after,
                t_before,
                t_after,
            )
        )
        n = conn.execute("SELECT count(*) AS n FROM bills").fetchone()["n"]

    out = [
        "# Query plans: before and after (generated)",
        "",
        f"Generated by `uv run claimlens explain` on {datetime.now():%Y-%m-%d %H:%M} against **{n:,} rows** in `bills`.",
        f"Times are the median `Execution Time` of {RUNS} runs of `EXPLAIN (ANALYZE)` on a laptop (PostgreSQL 17 in Docker).",
        '"Before" drops the index inside a transaction that is rolled back (or uses an unpartitioned copy).',
        "",
        "| Query | Index / structure | Before (ms) | After (ms) | Speed-up | Plan before → after |",
        "|---|---|---:|---:|---:|---|",
    ]
    for title, idx, tb, ta, nb, na in summary:
        out.append(f"| {title} | `{idx}` | {tb:.3f} | {ta:.3f} | {tb / ta:.0f}x | {nb} → {na} |")
    out += ["", *sections]
    (ROOT / "docs" / "query_plans.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out[: 8 + len(summary)]))


def _section(title, index, sql, params, before, after, tb, ta) -> str:
    return "\n".join(
        [
            f"## {title}",
            "",
            f"Index/structure: `{index}`  ·  parameters: `{params}`",
            "",
            "```sql",
            sql.strip(),
            "```",
            "",
            f"**Before** ({tb:.3f} ms)",
            "",
            "```",
            before,
            "```",
            "",
            f"**After** ({ta:.3f} ms)",
            "",
            "```",
            after,
            "```",
            "",
        ]
    )


if __name__ == "__main__":
    main()
