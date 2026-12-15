"""Baselines B0 (majority) and B2 (LLM-only RAG judge).

B2 is the "just ask the LLM" design many teams would build. It gets:
  * the policy rules retrieved with Postgres full-text search (general rules + the category's rules),
  * the claim form and the raw bill text,
  * the employee's other bills during the trip, from the database (so it *can* spot duplicates and
    daily totals),
and decides on its own. It shares nothing with ClaimLens's engine, so the comparison isolates the value
of rules-as-code plus verified extraction.
"""

from __future__ import annotations

import json

from claimlens import db
from claimlens import repository as repo
from claimlens.config import get_settings
from claimlens.extraction.llm import LLMError, call_json
from claimlens.extraction.regex_parser import guess_category
from claimlens.policy.engine import load_policy

JUDGE_VERSION = "judge-v1"
JUDGE_SYSTEM = """You are a finance reviewer. Decide ONE expense claim using ONLY the policy rules given.
Apply the checks strictly in the policy's order of checks; the FIRST failing check decides the claim and is
the rule you cite. If every check passes, approve and cite the category rule (meal R3.1, cab R4.1, hotel R5.1,
train R6.1). Decisions: approve | reject | needs_more_info. Give a one-sentence reason. Return JSON only."""
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["approve", "reject", "needs_more_info"]},
        "rule_id": {"type": "string"},
        "reason": {"type": "string", "maxLength": 240},
    },
    "required": ["decision", "rule_id", "reason"],
}
ORDER = (
    "Order of checks: 1 R1.2 complete bill -> 2 R1.4 duplicate -> 3 R1.1 submission window -> "
    "4 R1.3 within trip -> 5 R1.5 claim <= total -> 6 category limits (R3.2 then R3.1 meal; R4.1 cab with a "
    "known time; R5.2 hotel; R6.1 train) -> 7 evidence (R4.2 cab, R5.1 hotel, R6.2 train) -> 8 R2.1 GSTIN "
    "on bills >= Rs 5,000 -> approve."
)
CATEGORY_QUERY = {
    "meal": "meal alcohol daily cap",
    "cab": "cab ride time airport railway",
    "hotel": "hotel tariff night approval",
    "train": "train class PNR",
}


def _context(form: dict, text: str) -> str:
    s = get_settings()
    version = load_policy(str(s.policy_path)).version
    cat = guess_category(text)
    with db.connection() as conn:
        general = [r for r in repo.policy_rules(conn, version).values() if r["rule_id"].startswith(("R1.", "R2."))]
        retrieved = repo.search_rules(conn, version, CATEGORY_QUERY[cat], limit=3)  # RAG: full-text search
        hist = conn.execute(
            """SELECT expense_date, vendor, bill_no, amount, category FROM bills
               WHERE employee_id = %s AND expense_date BETWEEN %s AND %s AND status IN ('reimbursed', 'approved')
               ORDER BY expense_date""",
            (form["employee_id"], form["trip_start"], form["trip_end"]),
        ).fetchall()
    rules = "\n".join(f"{r['rule_id']} {r['title']}: {r['body']}" for r in general + list(retrieved))
    params = load_policy(str(s.policy_path)).params
    caps = f"Meal daily caps: {params['meal_daily_cap']}. Train classes allowed: {params['train_classes_allowed']}."
    past = (
        "\n".join(
            f"- {h['expense_date']} {h['category']} {h['vendor']} bill {h['bill_no']} Rs {h['amount']}" for h in hist
        )
        or "- none"
    )
    claim = {k: v for k, v in form.items() if k not in ("bill_file",)}
    return (
        f"POLICY RULES:\n{rules}\n{caps}\n{ORDER}\n\nCLAIM FORM:\n{json.dumps(claim)}\n\n"
        f"EMPLOYEE'S ALREADY-REIMBURSED BILLS DURING THIS TRIP:\n{past}\n\nBILL TEXT:\n{text}"
    )


def llm_judge(form: dict, text: str) -> dict:
    user = _context(form, text)
    try:
        out, _ = call_json(JUDGE_SYSTEM, user, JUDGE_SCHEMA, f"{JUDGE_VERSION}|{user}")
    except LLMError as exc:
        return {
            "claim_id": form["claim_id"],
            "decision": "needs_more_info",
            "rule": "R1.2",
            "route": "human_review",
            "reason": f"judge failed: {exc}"[:200],
        }
    return {
        "claim_id": form["claim_id"],
        "decision": out.get("decision", "needs_more_info"),
        "rule": (out.get("rule_id") or "").strip().upper(),
        "route": "auto",
        "reason": out.get("reason", "")[:300],
    }


def majority(form: dict) -> dict:
    # most frequent (decision, rule) in data/labels/dev_labels.csv: approve / R3.1
    return {
        "claim_id": form["claim_id"],
        "decision": "approve",
        "rule": "R3.1",
        "route": "auto",
        "reason": "majority-class baseline",
    }
