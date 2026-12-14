# API

FastAPI. Interactive OpenAPI docs are at **`/docs`** when the server runs (`uv run claimlens serve` or
`docker compose up`). The reviewer console is at **`/`**.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{"status":"ok","database":"ok"}`, or 503 when the DB is unreachable |
| GET | `/version` | `commit_sha`, `app_version`, `engine_version`, `policy_version`, `model`, `prompt_version` |
| POST | `/claims` | submit a claim form plus bill text; returns the decision |
| POST | `/claims/upload` | multipart: `form_json` (the claim form as JSON) plus `bill` (.txt or text-layer .pdf, ≤ 2 MB) |
| GET | `/claims?status=&limit=` | recent claims with their latest decision |
| GET | `/claims/{claim_id}` | claim, extraction, all decisions, full audit trail |
| GET | `/review-queue` | claims waiting for a person, with the reasons |
| POST | `/review-queue/{claim_id}/resolve` | a reviewer confirms or overrides; stored as a new decision plus an audit row |
| GET | `/policy/rules` | the policy in force |
| GET | `/policy/search?q=` | Postgres full-text search over rule texts |
| GET | `/employees/{id}/bills?date_from=&date_to=` | employee timeline (uses `bills_emp_date_idx`) |
| GET | `/investigate/gstin/{gstin}` | every bill carrying a GSTIN (uses the GIN index) |
| GET | `/stats` | decision mix for the dashboard |
| GET | `/samples` | dev-split claims for the demo UI (inputs only, no labels) |

## Submit a claim

```bash
curl -s localhost:8000/claims -H 'Content-Type: application/json' -d '{
  "claim_id": "CLM-DEMO-0001", "employee_id": "EMP-1001", "trip_purpose": "Client workshop",
  "trip_start": "2026-11-12", "trip_end": "2026-11-14", "submitted_on": "2026-11-16",
  "amount_claimed": 614,
  "bill_text": "The Filter Coffee House | Bill#TKN397076\n12 November 2026 16.41 hrs\nSub Total Rs.557.00\nAmount Payable Rs.614.00"
}'
```

Response (abridged):

```json
{
  "claim_id": "CLM-DEMO-0001",
  "decision": "approve",
  "rule_id": "R3.1",
  "reason": "Meal of Rs 614.00; day total Rs 614.00 within the E1 cap. All policy checks passed (R3.1).",
  "next_action": "Reimburse the amount claimed.",
  "route": "auto",
  "review_reasons": [],
  "model": "llm:ollama/qwen3:4b+verified",
  "trace": [{"rule": "R1.2", "result": "pass", "detail": "complete"}, "..."],
  "extraction": {"fields": {"vendor": "The Filter Coffee House", "total": "614.00", "...": "..."},
                 "evidence": {"total": "Amount Payable Rs.614.00"}, "flags": [], "gstin_valid": false}
}
```

- `decision` is one of `approve`, `reject`, `needs_more_info`.
- `route` is `human_review` when a value could not be verified on the bill. The decision is then
  a proposal waiting in `/review-queue`.

## Errors

| Status | When |
|---|---|
| 422 | missing or invalid field, `amount_claimed <= 0`, `trip_end < trip_start`, unknown employee, unknown rule in a review, unreadable PDF |
| 404 | claim not found |
| 409 | resolving a claim that isn't waiting for review |
| 413 / 415 | upload larger than 2 MB / not .txt or .pdf |
| 503 | database unreachable |
