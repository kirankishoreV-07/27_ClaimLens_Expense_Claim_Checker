# ClaimLens

**AI-led, human-assured expense claim checking.** ValueHealth AI/ML hackathon, Track A (Expense Claim Checker), **Team 27**.

ClaimLens reads an expense bill (text or PDF), checks it against a numbered company policy, and returns
**approve / reject / needs more info**. Every answer comes with:
- the **rule number**;
- a **one-line reason**;
- the **next step**;
- whether it was **decided automatically or sent to a person**.

Every decision is stored with its audit record in one database transaction.

> **The LLM reads; code decides; the database remembers.**

![ClaimLens architecture](docs/assets/architecture.png)

- **Live demo:** <https://claimlens-j64n.onrender.com> (free hosting: the first visit can take about a minute to wake up). Or run it locally with one command (below).
- **Demo video (1:51, narrated):** [`docs/media/ClaimLens-demo.mp4`](docs/media/ClaimLens-demo.mp4)
- **Project report (6-page PDF):** [`docs/ClaimLens-Project-Report.pdf`](docs/ClaimLens-Project-Report.pdf)
- **Results:** [`docs/evaluation.md`](docs/evaluation.md)
- **Design and research:** [`docs/architecture.md`](docs/architecture.md), [`docs/planning/03_RESEARCH_AND_DESIGN.md`](docs/planning/03_RESEARCH_AND_DESIGN.md)

## The problem

Finance teams check every bill by hand. The cost is in the messy cases, not the decision itself:
- GBTA: an expense report costs **$58 and 20 minutes** to process;
- **19%** of reports have errors or missing information, costing **$52 and 18 minutes more** each;
- duplicates and out-of-policy claims leak money (ACFE 2026: median expense-fraud loss **$36k**).

The market pattern (Ramp, AppZen) is to cite the policy rule, auto-close only the clear cases, and leave
the final say to a person. ClaimLens follows that pattern. Its "needs more info" answers name the exact
missing item, which is where most of the rework goes.

## How it works

```
bill ──► regex reader ─┐
     └─► LLM reader ───┴─► VERIFY ──► one transaction: claim → bill (UNIQUE blocks duplicates)
          (JSON schema +    every value      → SQL window: day's meal total → POLICY ENGINE
           evidence quote)  must be printed  → decision + rule + reason + next step + route → audit row
                            on the bill
```

1. **Two readers.**
   - A deterministic regex reader, which is also baseline B1.
   - A local LLM (`qwen3:4b` via Ollama, or Gemini), which returns schema-constrained JSON with a quote for each field.
2. **Verification.**
   - A value the LLM gives that isn't printed on the bill is replaced by the grounded regex value, or dropped.
   - When the two readers disagree, the claim goes to a human reviewer.
   - GSTIN validity is computed from its checksum, never asked of the LLM.
   - We never use the LLM's self-reported confidence: research shows it barely predicts errors (AUROC ≈ 0.55, arXiv 2611.30119).
3. **Rules as code.** The engine applies [`policy/POLICY.md`](policy/POLICY.md) §8 in order; thresholds live in `policy/rules.yaml`.
4. **The database enforces** what must never be wrong:
   - duplicates are a `UNIQUE` index, not a flag;
   - the daily meal cap is a window function over all of the employee's bills that day;
   - a decision and its audit row commit together or not at all.

## Results

Decision accuracy (the official metric) on our **sealed test set** (37 claims, 14 in bill layouts never
seen during development). Full tables, confusion matrices and error analysis: [`docs/evaluation.md`](docs/evaluation.md).

| System | Test decision acc. | False approvals | Auto-decided |
|---|---:|---:|---:|
| Majority class (B0) | 40.5% (15/37) | 22 | 100% |
| Regex reader + same policy engine (B1) | 78.4% (29/37) | 0 | 97% |
| LLM-only judge with retrieved policy (B2) | 43.2% (16/37) | 20 | 100% |
| **ClaimLens** | **91.9% (34/37)** | **1** | 84% |

The same model that is a poor judge (B2) is a good reader once every value it reads is verified.
At OCR noise level 2, ClaimLens scores 6/6 against the regex baseline's 3/6. All three test errors are
explained in `docs/evaluation.md`. Each was a case where the two readers did not agree. A post-test
change, validated on dev only, now sends exactly those cases to a reviewer. The submitted predictions are
the frozen system's output.

Dev (87 claims, used for tuning):
- majority 39.1%
- regex + same engine 89.7%
- **ClaimLens 100.0%**, 0 false approvals, 91% decided automatically

This is optimistic: every dev error was studied and fixed.

Test-set predictions: [`predictions/test_predictions.csv`](predictions/test_predictions.csv).

## Run it

**One command** (Docker):

```bash
cp .env.example .env    # set POSTGRES_PASSWORD
docker compose up --build
```

- Reviewer console: http://localhost:8000
- API docs: http://localhost:8000/docs
- `/health` and `/version` (commit SHA, model, policy version)

**Local** (Python 3.12, [uv](https://docs.astral.sh/uv/)):

```bash
uv sync
docker compose up -d db
uv run claimlens setup        # schema, policy, 400 employees, 50k-bill history, indexes
uv run pytest -q              # 89 tests
uv run claimlens serve
```

**Reproduce the evaluation** (no LLM or API key needed: model answers are cached in `data/llm_cache/`):

```bash
uv run claimlens predict --split test --system claimlens
uv run claimlens predict --split test --system regex
uv run claimlens predict --split test --system majority
uv run claimlens evaluate --split test
```

See [`docs/runbook.md`](docs/runbook.md) for the LLM choice, policy changes and troubleshooting.

## Data

All data is synthetic and generated by a seeded script. Details in [`DATA.md`](DATA.md).
- 124 claims across 27 scenarios that cover every rule.
- Labels are checked by an **independent oracle** on the clean truth; the product only sees the messy rendered bill.
- The test set was **sealed (SHA-256) in the first commit, before any product code existed**. 4 bill layouts appear only in test.

## Schema, indexes and query plans

PostgreSQL 17:
- constraints and CHECKs on every table;
- the rule id is stored per decision, with a foreign key to the policy version;
- `bills` is range-partitioned by month (50k history rows).

Three indexes, each justified by `EXPLAIN ANALYZE` before and after ([`docs/query_plans.md`](docs/query_plans.md)):

| Index | Query | Before → after |
|---|---|---|
| `UNIQUE (vendor_norm, bill_no, expense_date, amount)` | duplicate check, every claim | 0.109 → 0.009 ms |
| `(employee_id, expense_date) INCLUDE (...)` | daily meal cap (window function), employee timeline | 0.129 → 0.019 ms; 0.597 → 0.045 ms (index-only) |
| GIN `jsonb_path_ops` on `extraction` | "every bill with this GSTIN" | 3.6 → 0.17 ms |

Monthly partitioning prunes the monthly report from 2.17 to 0.34 ms. Its costs (the GSTIN lookup can't
prune, the partition key must be in unique keys) and the 50M-row reasoning are in
[`docs/data_model.md`](docs/data_model.md).

## Stretch goals done

- Partitioning with measured pruning.
- Decision and audit in one transaction (with a crash test).
- JSONB + GIN.
- Postgres full-text search over the rules (retrieval for the LLM-judge baseline and `/policy/search`).
- Dockerfile, GitHub Actions CI.

## Limitations

The important ones:
- text bills only (no photos);
- exact-key duplicate detection;
- identifiers are never OCR-noised in our data;
- a small local model;
- a 37-claim test set;
- no authentication.

Full list: [`docs/limitations.md`](docs/limitations.md).

## Repository map

| Path | What |
|---|---|
| `src/claimlens/extraction/` | parsers, regex reader, LLM reader, verification |
| `src/claimlens/policy/engine.py` | the policy as code |
| `src/claimlens/service.py` | the single-transaction claim pipeline |
| `src/claimlens/api/` | FastAPI and the reviewer console |
| `src/claimlens/evaluation/` | predict, score, baselines |
| `db/` | schema and indexes |
| `datagen/` | data generator and label oracle |
| `docs/` | architecture, data model, API, evaluation, runbook, limitations, query plans |
| `AI_USAGE.md` | how AI was used and where it was wrong |

## Who built what

**Team 27.** Everything in this repository (research, policy, data generator and sealed split, data layer,
extraction and verification, policy engine, API and console, evaluation, docs, deployment, report and video)
was built by one member, working with AI coding assistants as described in [`AI_USAGE.md`](AI_USAGE.md).

| Member | GitHub | Contribution |
|---|---|---|
| Kiran Kishore V | [@kirankishoreV-07](https://github.com/kirankishoreV-07) | all of the above (sole contributor) |
