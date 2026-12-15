# Architecture

ClaimLens turns one expense claim (a claim form plus a bill) into **approve / reject / needs more info**,
with the **rule number**, a **one-line reason**, the **next step**, and a **route**: decided automatically
or sent to a person. The design follows one principle:

> **The LLM reads; code decides; the database remembers.**
> The LLM does the one thing code can't do well: read messy, OCR-noisy bills in many layouts.
> Code does what LLMs do badly: exact thresholds, arithmetic across many bills, the same answer every
> time. PostgreSQL enforces what must never be wrong: duplicates, constraints, and an audit trail that
> can't be missing.

## Pipeline

![ClaimLens architecture](assets/architecture.png)

Source: [`assets/architecture.svg`](assets/architecture.svg).

```
 claim form (JSON)  +  bill (.txt, or .pdf -> pypdf text layer)
                         │
      ┌──────────────────┴───────────────────┐
      ▼                                      ▼
 REGEX READER  (extraction/regex_parser.py)   LLM READER  (extraction/llm.py)
 labels + patterns, OCR digit repair         one prompt, JSON-schema-constrained output,
 always runs; also baseline B1               evidence quote per field, temperature 0,
                                             providers: Ollama | Gemini | Fake, on-disk cache
      └──────────────────┬───────────────────┘
                         ▼
 VERIFY  (extraction/verify.py)
   * every LLM value must be printed on the bill (vendor, bill no, date, total, time, GSTIN, PNR)
   * ungrounded -> use the grounded regex value, else drop it (-> R1.2 needs more info, never a guess)
   * LLM and regex disagree (total, date, category, "two totals") -> review flag
   * GSTIN validity = state code + mod-36 checksum, computed, never asked of the LLM
                         ▼
 ONE DATABASE TRANSACTION  (service.py)
   1. claims row (extraction JSONB)
   2. bills row  -> UNIQUE (vendor_norm, bill_no, expense_date, amount) rejects a duplicate insert
   3. cross-claim facts in SQL: SUM(amount) OVER (PARTITION BY employee_id, expense_date)
   4. POLICY ENGINE (policy/engine.py): POLICY.md section 8 order, thresholds from rules.yaml
   5. decisions row + audit_log row (trace of every check, flags, evidence, facts)
   any failure -> rollback: no decision without its audit record, no orphan bill
                         ▼
 SERVE  FastAPI (api/main.py) + reviewer console (api/static/index.html)
```

## Why each piece is there

| Decision | Reason (evidence in `docs/planning/03_RESEARCH_AND_DESIGN.md`) |
|---|---|
| Two independent readers (regex + LLM) | invoice2data's "deterministic first" pattern. The regex reader is the baseline (B1) and a cross-check. Two readers that disagree are a cheap, honest uncertainty signal. |
| Grounding check on every LLM value | LMDX (arXiv 2309.10952): grounded extraction catches hallucinations. An invented total or date can't reach the policy engine. |
| No self-reported LLM confidence | arXiv 2611.30119: verbalised confidence barely predicts errors (AUROC ≈ 0.55). Routing uses checks we can verify instead. |
| Rules as code, thresholds in YAML | Money decisions must be repeatable. Kickoff rule changes are a YAML/engine edit plus a test (see `runbook.md`). |
| Duplicate = UNIQUE index, not a soft flag | AppZen: auditors cleared 10 out of 10 correct AI duplicate flags. A constraint can't be waved through. |
| Daily cap = SQL window function | The cap spans claims and history. The database computes it over all of the employee's approved bills for that day. |
| Decision + audit in one transaction | A decision without its audit row (or the reverse) can't exist. `tests/test_service_db.py::test_failure_mid_transaction_leaves_nothing` proves it. |
| Route = `human_review` when verification flags exist | Ramp/ValueHealth pattern: automate the predictable, escalate the uncertain. The engine still proposes a decision; a reviewer confirms or overrides in `/review-queue`. |

## Modules

| Path | Role |
|---|---|
| `src/claimlens/extraction/text.py` | money / date / time parsing with OCR repair (O→0, l→1, S→5, B→8) |
| `src/claimlens/extraction/gstin.py` | GSTIN format, state code and mod-36 checksum |
| `src/claimlens/extraction/regex_parser.py` | deterministic reader (baseline B1) |
| `src/claimlens/extraction/llm.py` | prompt, JSON schema, providers, cache, one repair retry |
| `src/claimlens/extraction/verify.py` | grounding, agreement and review flags |
| `src/claimlens/extraction/pipeline.py` | `extract_bill(text, mode)` |
| `src/claimlens/policy/engine.py` | `decide()`: pure function, no I/O, fully unit-tested |
| `src/claimlens/repository.py` | every SQL statement (parameterised only) |
| `src/claimlens/service.py` | `process_claim()`: the single transaction |
| `src/claimlens/api/main.py` | HTTP API, OpenAPI docs at `/docs` |
| `src/claimlens/evaluation/` | predict, score, baselines, field-level extraction eval |
| `datagen/` | synthetic data generator + independent label oracle (never imported by the product) |

## Failure behaviour

| Failure | Behaviour |
|---|---|
| LLM down, timeout or invalid JSON (after one retry) | regex reading is used, flag `llm_unavailable` → human review |
| Value not printed on the bill | dropped or replaced by the grounded regex value, flagged |
| Database down | `/health` returns 503; API returns 503 "database unavailable" |
| Bad input (missing field, negative amount, trip end before start, unknown employee) | 422 with a clear message |
| Upload not .txt/.pdf, larger than 2 MB, or an unreadable PDF | 415 / 413 / 422 |
| Crash between the bill insert and the decision | whole transaction rolled back |
