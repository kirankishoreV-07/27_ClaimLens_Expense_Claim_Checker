# ClaimLens: Research and Design (written before any code)

> Track A, *Expense Claim Checker*, built as a ValueHealth-style **intake-to-decision** product.
> This file records **why** the system looks the way it does. Each design choice traces back to a
> research finding or a line of the Track A brief.

---

## 1. The real problem (verified numbers)

| Finding | Source | What it means for us |
|---|---|---|
| Processing one expense report costs **$58 and 20 min**; **19%** contain errors or **missing information**, costing **$52 and 18 min more** each to fix | GBTA Foundation / HRS study (gbta.org, "How much do expense reports really cost a company?") | Most of the cost is **rework on incomplete claims**, not the decision itself. So *needs more info*, with the exact missing item named, is a first-class output. |
| Expense-reimbursement fraud has a **median loss of $36,000 per case** (2026 report; $50,000 in 2024) | ACFE *Occupational Fraud 2026: A Report to the Nations* | Small per-claim leaks add up. Duplicates and out-of-policy claims must be caught **before payment**. |
| At one AppZen customer, **10 duplicate expenses were correctly flagged by AI, and auditors cleared all 10** as false positives | AppZen blog, "AI isn't hurting your expense policy compliance. Overrides are." | A duplicate should be **blocked by the database** (unique index), not left as a soft flag a tired reviewer can wave through. |
| AI-generated documents went from **0% to 70.8%** of flagged fraudulent receipts (Mar 2025 → May 2026) | AppZen, *Expense audit: from sampling to full coverage* | Reading the document is not enough. Check facts that can be verified: GSTIN checksum, dates against the trip, duplicates in history. |
| Ramp Policy Agent applies the written policy to **every** expense and **shows which policy rule** drove each recommendation; "reviewers always retain final authority" | support.ramp.com, *Policy Agent overview* | The market standard is **rule citation + human final say + auto-approve only the clear cases**. Our output contract copies it: decision + rule + reason + route. |
| ValueHealth: *"84% of initial applications were incomplete; obtaining the missing information took 8 days"*; *"Automate the predictable. Escalate the uncertain."* | valuehealthai.com (PSP automation pages) | Same pattern in the panel's own domain. See `02_VALUEHEALTH_ALIGNED_TRACK_SELECTION.md`. |

**Problem statement.** A finance reviewer checks every bill by hand. The expensive part is the messy
document, the missing field, the unexplained verdict, and the duplicate that slips through on a busy
day. ClaimLens reads each bill, checks it against a numbered policy, and returns
**approve / reject / needs more info** with the **rule number**, a **one-line reason**, and the **next step**.
It auto-closes only the claims it can verify and sends the rest to a person with the reason.
Every decision is stored with an audit record in the same transaction.

---

## 2. What the research says about the AI part

| Paper | Finding | Design decision it drives |
|---|---|---|
| **LMDX**: Perot et al., *Language Model-based Document Information Extraction and Localization* (arXiv 2309.10952) | LLM extraction works when every value is **grounded** (localized) in the source, which also catches hallucinations | Each extracted field comes with an **evidence quote**. Code checks the value actually appears in the bill text. Ungrounded value → not trusted → routed to human review. |
| **Srivastava & Casas Hernandez**, *Could This BE Any More Wrong? Teaching VLMs to Know What They Don't Know in Document Extraction* (arXiv 2611.30119) | A model's **verbalized confidence barely predicts its errors (AUROC 0.53–0.56)**; signals derived from the document do much better | We **do not ask the LLM how confident it is**. Uncertainty comes from checks we can verify: grounding, LLM-vs-regex agreement on the total, GSTIN checksum. |
| **Gómez & Sánchez**, *Information Extraction from Electricity Invoices with General-Purpose LLMs* (arXiv 2604.25927) | Prompt design (few-shot) moves F1 by **>19 points**; hyperparameters barely matter; document template drives difficulty | We tune the **prompt and few-shot examples on dev only**, and keep some **bill layouts unseen** until the sealed test. |
| **Anvari**, *From Pixels to Pairs: LLM Key-Value Extraction in Noisy Document Settings* (arXiv 2609.17538) | Clean-text accuracy **does not predict** accuracy on OCR-noisy text, and more few-shot examples are not always better | Our bills deliberately include OCR noise (O↔0, l↔1, broken spacing). We report extraction accuracy **per field and per noise level**, not just one number. |
| **Berghaus et al.**, *Multi-Modal Vision vs. Text-Based Parsing for Invoice Processing* (arXiv 2509.04469) | Image input can beat text parsing for scanned invoices | Known limitation. Our bills are text and text-layer PDFs, so a vision path is future work. |
| **SROIE**, ICDAR 2019 (arXiv 2103.10213) | The standard receipt fields are company, date, address, total | Our extraction schema is a superset: vendor, date, time, total, GSTIN, bill no., category, plus category-specific fields. |

### Public repos we learned from (patterns only, no code copied)
- **invoice2data** (github.com/invoice-x/invoice2data): *deterministic-first*. Templates and regex run first; the LLM is an opt-in fallback, with a mock provider so tests never touch the network. **Adopted**: our regex parser always runs, the LLM is a pluggable provider, and the test suite uses a fake provider.
- **docling** (github.com/docling-project/docling): structured extraction against a schema spec. **Adopted**: one Pydantic schema is the contract for both the LLM and regex extractors.
- **structured-data-extractor** (github.com/patie03/structured-data-extractor): constrained JSON decoding → Pydantic validation gate → on failure, a reflection retry or a dead-letter queue. **Adopted**: schema-constrained output, a Pydantic gate, one repair retry, and failures go to the **review queue** instead of crashing.

---

## 3. Architecture

```
            claim form (employee, grade, trip dates, purpose, approval ref)
                 +  bill  (text  or  PDF → pypdf text layer)
                                   │
         ┌─────────────────────────┼──────────────────────────┐
         ▼                                                    ▼
 1a. REGEX PRE-PARSER (always runs)              1b. LLM EXTRACTOR (pluggable)
     amounts+labels, dates, times, GSTIN,            Gemini (google-genai) | Ollama | fake
     PNR, travel class, keywords                     JSON-schema output + evidence quotes
         └─────────────────────────┬──────────────────────────┘
                                   ▼
 2. RECONCILE + VERIFY   grounding check (value must appear in bill text) · GSTIN checksum ·
                         LLM vs regex total agreement · normalise ₹/Rs/INR, dates, OCR noise
                         → Extraction{fields, evidence, flags[]}
                                   ▼
 3. STORE                claims.extraction JSONB (GIN) · bills row (partitioned by month)
                         UNIQUE(vendor_norm, bill_no, expense_date, amount) ← duplicate = constraint
                                   ▼
 4. POLICY ENGINE        rules as code, versioned; ordered checks from POLICY.md §8
                         cross-claim facts from SQL:  SUM(amount) OVER (PARTITION BY employee, day)
                         rule text from policy_rules (Postgres full-text search, GIN)
                                   ▼
 5. DECISION             decision · rule_id · one-line reason · next action · route(auto|human_review)
                         decision + audit_log row written in ONE transaction
                                   ▼
 6. SERVE                FastAPI (/health /version /claims /review-queue /policy/search) + reviewer UI
```

**Why rules are code and not LLM output.** Money decisions must be repeatable and explainable.
The LLM does what code can't (read messy documents). Code does what the LLM is unreliable at (arithmetic
across many bills, exact thresholds, the same answer every time). We prove this with an ablation:
an **LLM-only RAG judge** baseline that reads the retrieved policy and decides.

**Why PostgreSQL and not a document store.** The decisions depend on relational, aggregate queries:
daily totals per employee (window functions), duplicate detection (composite unique index), and
employee/date-range lookups. The raw extraction is semi-structured, so it goes in a **JSONB column with
a GIN index**. That gives document-store flexibility without a second database.

---

## 4. Honest evaluation design (the 35% + 20%)

1. **Labels are not produced by the system under test.** Every synthetic claim comes from a *scenario*
   that states its intended decision and rule. An **independent label oracle** then applies the policy
   to the generator's *clean ground-truth fields*. Generation fails if the two disagree. The system under
   test only ever sees the *messy rendered bill*.
2. **Sealed first.** The split script plus seed are committed, and the test set is sealed (SHA-256
   recorded) **before** any extraction or engine code exists. Commit history shows this.
3. **Unseen layouts.** Some bill templates appear **only** in the test set, so the test measures
   generalisation to new formats, not memorisation.
4. **Ablation table** on dev and test:
   - B0 majority class
   - B1 regex extraction + the same policy engine (isolates the LLM's value)
   - B2 LLM-only RAG judge (isolates the value of rules-as-code)
   - **ClaimLens** (hybrid)
5. Report **decision accuracy** (the official metric), **decision+rule accuracy**, a per-class confusion
   matrix, **auto-decided accuracy vs review rate**, and **false approvals** (the costliest error).
6. Every error on dev gets a written cause in `docs/evaluation.md`. Test-set errors are reported, never fixed.

---

## 5. Stack (all free; current as of Dec 2026)

| Layer | Choice | Why |
|---|---|---|
| Language / env | Python 3.12, **uv** (lockfile) | pinned, fast, one-command setup |
| API | **FastAPI** + Pydantic v2 | typed contracts, automatic OpenAPI docs |
| LLM | **google-genai** (Gemini Flash) or **Ollama** (local `qwen3:4b`), behind one interface | free tier / fully local; no vendor lock-in; a fake provider for tests |
| PDF | **pypdf** (read), **reportlab** (generate synthetic PDFs) | text-layer PDFs, pure Python |
| DB | **PostgreSQL 17** in Docker Compose, **psycopg 3** | window functions, partial/covering indexes, declarative partitioning, JSONB+GIN, full-text search |
| Tests / quality | pytest, ruff, GitHub Actions | lint + tests on every push |
| Packaging | Dockerfile + compose service | `docker compose up` runs everything |
