"""ClaimLens HTTP API + reviewer console. OpenAPI docs at /docs.

uv run claimlens serve            # http://127.0.0.1:8000  (UI at /, API docs at /docs)
"""

from __future__ import annotations

import json
import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from claimlens import __version__, db
from claimlens import repository as repo
from claimlens.config import get_settings, git_sha
from claimlens.extraction.llm import PROMPT_VERSION, get_provider
from claimlens.extraction.text import read_bill
from claimlens.policy.engine import ENGINE_VERSION, load_policy
from claimlens.service import ClaimError, process_claim

log = logging.getLogger("claimlens.api")
STATIC = Path(__file__).parent / "static"
MAX_UPLOAD = 2 * 1024 * 1024

app = FastAPI(
    title="ClaimLens",
    version=__version__,
    description="AI-led, human-assured expense claim adjudication. Reads a bill, checks it against a numbered "
    "policy, and returns approve / reject / needs more info with the rule, a reason, the next step, "
    "and whether a human must confirm.",
)


# ------------------------------------------------------------------ models
class ClaimForm(BaseModel):
    claim_id: str = Field(min_length=3, max_length=60, examples=["CLM-DEMO-0001"])
    employee_id: str = Field(pattern=r"^EMP-\d+$", examples=["EMP-1001"])
    trip_purpose: str = Field(min_length=2, max_length=200)
    trip_start: date
    trip_end: date
    submitted_on: date
    amount_claimed: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    category: Literal["meal", "cab", "hotel", "train"] | None = None
    prior_approval_ref: str | None = Field(default=None, max_length=40)


class ClaimIn(ClaimForm):
    bill_text: str = Field(min_length=10, max_length=20000, description="Text of the bill (or its OCR output)")


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject", "needs_more_info"]
    rule_id: str = Field(pattern=r"^R\d+\.\d+$")
    reviewer: str = Field(min_length=2, max_length=60)
    note: str = Field(min_length=3, max_length=300)


# ------------------------------------------------------------------ errors
@app.exception_handler(ClaimError)
async def _claim_error(_, exc: ClaimError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(psycopg.OperationalError)
async def _db_down(_, exc: psycopg.OperationalError):
    log.error("database unavailable: %s", exc)
    return JSONResponse(status_code=503, content={"detail": "database unavailable"})


def _jsonable(row: dict | None) -> dict | None:
    return None if row is None else json.loads(json.dumps(row, default=str))


# ------------------------------------------------------------------ meta
@app.get("/health", tags=["meta"])
def health():
    ok = db.ping()
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "status": "ok" if ok else "degraded",
            "database": "ok" if ok else "unreachable",
            "llm_provider": get_settings().llm_provider,
        },
    )


@app.get("/version", tags=["meta"])
def version():
    s = get_settings()
    provider = get_provider()
    return {
        "app_version": __version__,
        "commit_sha": git_sha(),
        "engine_version": ENGINE_VERSION,
        "policy_version": load_policy(str(s.policy_path)).version,
        "model": provider.name if provider else "none (regex only)",
        "prompt_version": PROMPT_VERSION,
        "llm_live": _llm_live(s),
    }


def _llm_live(s) -> bool:
    """False on the hosted demo (no GPU): sample bills use cached model readings; new bills use the regex
    reader and go to human review (flag llm_unavailable)."""
    if s.llm_provider == "gemini":
        return bool(s.gemini_api_key)
    if s.llm_provider != "ollama":
        return False
    try:
        import httpx

        return httpx.get(f"{s.ollama_url.rstrip('/')}/api/version", timeout=1.0).status_code == 200
    except Exception:
        return False


# ------------------------------------------------------------------ claims
@app.post("/claims", tags=["claims"], summary="Submit a claim with bill text; returns the decision")
def submit_claim(body: ClaimIn):
    form = body.model_dump(exclude={"bill_text"}, mode="json")
    form["bill_file"] = "api.txt"
    return _jsonable(process_claim(form, body.bill_text, mode=_mode()))


@app.post("/claims/upload", tags=["claims"], summary="Submit a claim with a bill file (.txt or text-layer .pdf)")
async def upload_claim(
    form_json: Annotated[str, Form(description="ClaimForm as JSON")], bill: Annotated[UploadFile, File()]
):
    try:
        form = ClaimForm.model_validate_json(form_json).model_dump(mode="json")
    except ValueError as exc:
        raise HTTPException(422, f"invalid claim form: {exc}") from exc
    suffix = Path(bill.filename or "").suffix.lower()
    if suffix not in (".txt", ".pdf"):
        raise HTTPException(415, "bill must be .txt or .pdf")
    data = await bill.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "bill file larger than 2 MB")
    tmp = Path(get_settings().data_dir) / "uploads" / f"{form['claim_id']}{suffix}"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(data)
    try:
        text = read_bill(tmp)
    except Exception as exc:  # unreadable/corrupt PDF
        raise HTTPException(422, f"could not read the bill: {exc}") from exc
    form["bill_file"] = tmp.name
    return _jsonable(process_claim(form, text, mode=_mode()))


def _mode() -> str:
    return "regex" if get_settings().llm_provider == "none" else "llm"


@app.get("/claims", tags=["claims"])
def list_claims(
    status: Literal["decided", "in_review", "received"] | None = None, limit: int = Query(50, ge=1, le=500)
):
    with db.connection() as conn:
        rows = conn.execute(
            """SELECT c.claim_id, c.employee_id, c.amount_claimed, c.status, d.decision, d.rule_id, d.route,
                      d.reason, d.created_at
               FROM claims c
               LEFT JOIN LATERAL (SELECT * FROM decisions WHERE claim_id = c.claim_id
                                  ORDER BY created_at DESC, decision_id DESC LIMIT 1) d ON true
               WHERE (%s::text IS NULL OR c.status = %s)
               ORDER BY c.created_at DESC LIMIT %s""",
            (status, status, limit),
        ).fetchall()
    return [_jsonable(r) for r in rows]


@app.get("/claims/{claim_id}", tags=["claims"], summary="Claim, extraction, decisions and full audit trail")
def get_claim(claim_id: str):
    with db.connection() as conn:
        claim = conn.execute(
            """SELECT claim_id, employee_id, trip_purpose, trip_start, trip_end, submitted_on, amount_claimed,
                      prior_approval_ref, status, bill_text, extraction FROM claims WHERE claim_id = %s""",
            (claim_id,),
        ).fetchone()
        if claim is None:
            raise HTTPException(404, f"claim {claim_id} not found")
        decisions = conn.execute(
            "SELECT * FROM decisions WHERE claim_id = %s ORDER BY decision_id", (claim_id,)
        ).fetchall()
        audit = conn.execute(
            "SELECT event, actor, detail, created_at FROM audit_log WHERE claim_id = %s ORDER BY audit_id", (claim_id,)
        ).fetchall()
    return {
        "claim": _jsonable(claim),
        "decisions": [_jsonable(d) for d in decisions],
        "audit": [_jsonable(a) for a in audit],
    }


# ------------------------------------------------------------------ human review
@app.get("/review-queue", tags=["review"], summary="Claims waiting for a human, with the reasons")
def review_queue(limit: int = Query(100, ge=1, le=500)):
    with db.connection() as conn:
        rows = conn.execute(
            """SELECT c.claim_id, c.employee_id, c.amount_claimed, d.decision AS proposed_decision,
                      d.rule_id AS proposed_rule, d.reason, d.review_reasons, d.created_at
               FROM claims c JOIN LATERAL (SELECT * FROM decisions WHERE claim_id = c.claim_id
                                           ORDER BY decision_id DESC LIMIT 1) d ON true
               WHERE c.status = 'in_review' ORDER BY d.created_at LIMIT %s""",
            (limit,),
        ).fetchall()
    return [_jsonable(r) for r in rows]


@app.post("/review-queue/{claim_id}/resolve", tags=["review"], summary="A reviewer confirms or overrides")
def resolve(claim_id: str, body: ReviewIn):
    version = load_policy(str(get_settings().policy_path)).version
    with db.connection() as conn:
        claim = conn.execute("SELECT status FROM claims WHERE claim_id = %s FOR UPDATE", (claim_id,)).fetchone()
        if claim is None:
            raise HTTPException(404, f"claim {claim_id} not found")
        if claim["status"] != "in_review":
            raise HTTPException(409, f"claim {claim_id} is not waiting for review (status {claim['status']})")
        rules = repo.policy_rules(conn, version)
        if body.rule_id not in rules:
            raise HTTPException(422, f"unknown rule {body.rule_id} in policy v{version}")
        row = {
            "decision": body.decision,
            "rule_id": body.rule_id,
            "policy_version": version,
            "reason": f"Reviewer {body.reviewer}: {body.note}",
            "next_action": rules[body.rule_id]["next_action"],
            "route": "auto",
            "review_reasons": [],
            "decided_by": "reviewer",
            "engine_version": ENGINE_VERSION,
            "model": None,
        }
        decision_id = repo.write_decision(conn, claim_id, row, {"reviewer": body.reviewer, "note": body.note})
        status = {"approve": "approved", "reject": "rejected"}.get(body.decision, "pending")
        conn.execute("UPDATE bills SET status = %s WHERE claim_id = %s", (status, claim_id))
    return {"claim_id": claim_id, "decision_id": decision_id, **row}


# ------------------------------------------------------------------ policy, investigation
@app.get("/policy/rules", tags=["policy"])
def rules():
    version = load_policy(str(get_settings().policy_path)).version
    with db.connection() as conn:
        return {"policy_version": version, "rules": list(repo.policy_rules(conn, version).values())}


@app.get("/policy/search", tags=["policy"], summary="Full-text search over rule texts (the RAG retrieval step)")
def policy_search(q: str = Query(min_length=2, max_length=200), limit: int = Query(3, ge=1, le=14)):
    version = load_policy(str(get_settings().policy_path)).version
    with db.connection() as conn:
        return [_jsonable(r) for r in repo.search_rules(conn, version, q, limit)]


@app.get("/employees/{employee_id}/bills", tags=["investigation"], summary="Employee timeline (date range)")
def employee_bills(employee_id: str, date_from: date, date_to: date):
    if date_to < date_from:
        raise HTTPException(422, "date_to is before date_from")
    with db.connection() as conn:
        return [_jsonable(r) for r in conn.execute(repo.EMPLOYEE_RANGE_SQL, (employee_id, date_from, date_to))]


@app.get("/investigate/gstin/{gstin}", tags=["investigation"], summary="Every bill carrying a vendor GSTIN")
def gstin_bills(gstin: str, limit: int = Query(200, ge=1, le=2000)):
    if len(gstin) != 15:
        raise HTTPException(422, "a GSTIN has 15 characters")
    with db.connection() as conn:
        rows = conn.execute(repo.GSTIN_LOOKUP_SQL + " LIMIT %s", (json.dumps({"gstin": gstin.upper()}), limit))
        return [_jsonable(r) for r in rows]


@app.get("/stats", tags=["meta"], summary="Decision mix for the dashboard")
def stats():
    with db.connection() as conn:
        rows = conn.execute(
            """SELECT d.decision, d.route, count(*) AS n FROM claims c
               JOIN LATERAL (SELECT * FROM decisions WHERE claim_id = c.claim_id ORDER BY decision_id DESC LIMIT 1) d
               ON true GROUP BY 1, 2 ORDER BY 1, 2"""
        ).fetchall()
    return rows


@app.get("/samples", tags=["meta"], summary="Dev-split sample claims for the demo UI (form + bill text, no labels)")
def samples(limit: int = Query(87, ge=1, le=200)):
    from claimlens.extraction.repository_free import load_claim_inputs

    out = []
    for form, text in list(load_claim_inputs("dev"))[:limit]:
        out.append({"form": {k: v for k, v in form.items() if k != "bill_file"}, "bill_text": text})
    return out


# ------------------------------------------------------------------ demo (business walkthrough)
DEMO_SCENARIOS = [  # dev-split claims (never test); "expected" is the dev label, shown so viewers can check
    ("CLM-26-0006", "Team lunch within the daily cap", "meal", "approve", "R3.1"),
    ("CLM-26-0053", "Dinner bill that includes alcohol", "meal", "reject", "R3.2"),
    ("CLM-26-0018", "Second meal pushes the day over the cap", "meal", "reject", "R3.1"),
    ("CLM-26-0063", "Late-night cab home after a client event", "cab", "approve", "R4.1"),
    ("CLM-26-0106", "Daytime local cab", "cab", "reject", "R4.1"),
    ("CLM-26-0022", "Hotel above Rs 4,000 with no approval", "hotel", "needs_more_info", "R5.1"),
    ("CLM-26-0020", "Train ticket already reimbursed before", "train", "reject", "R1.4"),
    ("CLM-26-0052", "Train class above the grade", "train", "reject", "R6.1"),
    ("CLM-26-0036", "High-value bill with an invalid GSTIN", "hotel", "needs_more_info", "R2.1"),
    ("CLM-26-0119", "Receipt printing two different totals", "cab", "needs_more_info", "R1.2"),
    ("CLM-26-0003", "Bill submitted after 30 days", "cab", "reject", "R1.1"),
]


@app.get("/demo/scenarios", tags=["demo"], summary="Curated dev claims for the guided demo, with their dev labels")
def demo_scenarios():
    from claimlens.extraction.repository_free import load_claim_inputs

    inputs = {f["claim_id"]: (f, t) for f, t in load_claim_inputs("dev")}
    out = []
    for cid, title, cat, dec, rule in DEMO_SCENARIOS:
        form, text = inputs[cid]
        out.append(
            {
                "claim_id": cid,
                "title": title,
                "category": cat,
                "expected_decision": dec,
                "expected_rule": rule,
                "form": {k: v for k, v in form.items() if k != "bill_file"},
                "bill_text": text,
            }
        )
    return out


@app.post("/demo/reset", tags=["demo"], summary="Remove all live demo claims (the 50k-bill history stays)")
def demo_reset():
    with db.connection() as conn:
        n = conn.execute("SELECT count(*) AS n FROM claims").fetchone()["n"]
        repo.reset_live(conn)
    return {"removed_claims": n}


@app.get("/metrics", tags=["meta"], summary="Committed evaluation results (dev and sealed test)")
def metrics():
    root = Path(get_settings().data_dir).parent / "predictions"
    out = {}
    for split in ("dev", "test"):
        f = root / f"metrics_{split}.json"
        if f.exists():
            out[split] = json.loads(f.read_text(encoding="utf-8"))
    return out


# ------------------------------------------------------------------ UI
@app.get("/", include_in_schema=False)
def ui():
    return FileResponse(STATIC / "index.html")
