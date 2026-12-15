# AI_USAGE.md

## How AI was used

| Where | Tool | What it did | What a person checked |
|---|---|---|---|
| Research and design | Claude (coding agent), web search | found and summarised the industry numbers and papers in `docs/planning/03_RESEARCH_AND_DESIGN.md` | every number was opened at its source before it went into the doc |
| Code | Claude (coding agent) | wrote most of the code, tests and docs, in stages, with tests run after each stage | design choices, every failing test, generated data read by eye, the commit history |
| Product runtime | `qwen3:4b` via Ollama (local) | reads each bill into a JSON schema with evidence quotes | never trusted directly: every value is grounded against the bill text and cross-checked with a regex reader (`extraction/verify.py`) |
| Baseline B2 | same local model | "LLM-only judge": reads the retrieved policy and the claim, and decides | compared against the rules-as-code engine in `docs/evaluation.md` |

The runtime LLM never decides money. It reads; the policy engine decides; the database enforces duplicates
and the audit trail.

## Places the AI was wrong, and how we caught it

The full running log is in [`docs/planning/ai_mistakes_log.md`](docs/planning/ai_mistakes_log.md). These
are the ones that mattered most.

### 1. It made the "reproducible" dataset non-reproducible
The PDF writer it chose embedded a creation timestamp and a random document ID, so the same seed produced
different `bill.pdf` bytes on every run. That would have made the seal (`SEAL.json` hashes) and the "regenerate and
`git diff` is empty" promise false.
**Caught by:** hashing every generated file across two runs (42 PDFs differed).
**Fix:** reportlab `invariant=1`. Re-verified that the hashes are identical.

### 2. It produced a data defect that made labels debatable, and we re-sealed before any product code existed
The cab "email receipt" layout never printed the vendor name, only an email domain. Under R1.2 ("bill must
show the vendor name"), those bills' "approve" labels were arguable.
**Caught by:** auditing every layout against the R1.2 fields *before* writing extraction code.
**Fix:** the vendor name goes in the subject line. Re-sealed once, before any extraction or decision code
existed. Labels and split are byte-identical, and `SEAL.json` records why. Doing it later would have been
tuning on the test set.

### 3. It wired the wrong "next step" into every approval
The engine took `next_action` from the cited rule. On an *approval* under R3.1, it told the employee
"Inform the employee the daily meal cap was exceeded." All 74 tests passed, because no test looked at
`next_action` on an approval.
**Caught by:** reading the rules file side by side with an example response while writing `docs/api.md`.
**Fix:** approvals return "Reimburse the amount claimed."; failing rules keep their own action. A test now
pins both (`test_next_action_on_approve_is_reimburse_and_on_fail_is_the_rules`).

### 4. It over-trusted a rule it had tuned on dev, which cost a test claim
During dev error analysis the agent made the keyword check the final word on "airport / railway station",
because it fixed 8 dev mistakes where the LLM called "Station Rd" a station. On the sealed test, OCR split
"Airpo rt", and the rule overruled a *correct* LLM answer (CLM-26-0023).
**Caught by:** the single test run's error analysis.
**Fix:** reader disagreement now routes to a human, instead of either reader silently winning. Validated on
dev only. The test score reported is still the frozen system's.

### Also caught
- **A wrong count in its own docs:** it wrote "17 of 37 test claims are in unseen layouts". Counting the
  sealed labels gives 14. Corrected in README/DATA.md; the earlier commit message keeps the wrong number.
- **Unrealistic data:** cab trips between cities (Mumbai → Hyderabad) and hotels in the employee's home
  city. Caught by reading bills by eye.
- **A real brand name** ("Kingfisher-style Lager") in synthetic data. Renamed.
- **A self-recursive helper** created by its own global find-and-replace. Caught by a RecursionError.
- **A cache-key refactor that would have silently orphaned an in-progress LLM run's cached answers.**
  Caught by checking the key format before the run finished; the old key format was kept.
- **A false comment** in `db/indexes.sql` claiming primary keys covered every lookup on `decisions`. They don't
  (`decisions.claim_id` is a sequential scan). The comment now says so, and `data_model.md` lists the index we would add at scale.
- **An index comment that claimed an Index Only Scan** the plan didn't show. Corrected to match the measured
  plan in `docs/query_plans.md`.
