# Track Selection — Deep Analysis (v2, researched 2026-12-14)

> ⚠️ **Superseded by `02_VALUEHEALTH_ALIGNED_TRACK_SELECTION.md` (v3).** After reading ValueHealth's full site, the recommendation changed to **Track A**, framed as a ValueHealth-style intake-to-decision engine. This file is kept for the market research on all tracks.

> **Decision: Track C — Customer Support Resolution Agent.**
> Runner-up: Track A (Expense Claim Checker). B, D, E fail our "no model training" constraint.
> Read `00_HACKATHON_EXPECTATIONS.md` for the rules this is scored against.

---

## 0. How we decided (the method)

1. **Hard gate:** our team's own constraint, *no training / regression / forecasting*.
2. **Who is hiring?** Match the track to ValueHealth's actual business, because the judges and interviewers build those products.
3. **Real-world problem in 2026:** what's broken today, what existing products do, and where they still fail.
4. **Rubric fit:** score each track on the four weighted criteria (35 / 25 / 20 / 20).
5. **Feasibility in ~7 hours** with 3 people, free-tier LLMs, and data we must generate ourselves.
6. **Interview leverage:** how well the work prepares each member for the 45-minute face-to-face round.

---

## 1. Who is hiring: ValueHealth AI (from valuehealthai.com)

- Founded 2013 (Pennsylvania + India). Was acquired by PRA Health Sciences in 2018, and since 2023 has specialised in **pharma Patient Support Programs (PSP)**.
- **Products:** Patient Nexus (PSP platform on Salesforce), **Gen-AI e-Benefit Verification**, **Document Intake Automation** (emails/faxes/portals → EHR), FRM Portal ("Agentic AI"), **Call Centre Automation** (multilingual voice AI agents, intelligent routing).
- **Philosophy, in their words: "AI-Led. Human-Assured."** AI automates; humans oversee for quality and compliance. Healthcare-grade compliance: HIPAA, SOC 2, GDPR, ISO.

**What this tells us:** they build **AI agents that take actions inside regulated workflows, with humans in the loop for the uncertain cases.** The track that best shows that mindset is the one their interviewers will appreciate most.

| ValueHealth product | Closest track |
|---|---|
| Call Centre Automation / AI agents across the PSP lifecycle | **C** (agent + tools + policy + escalation to a human) |
| Document Intake Automation + Benefit Verification (read a document, check it against payer rules) | **A** (read bill, check against policy, needs-more-info) |
| Identity resolution across hub/pharmacy/payer data | **E** (record matching) |
| — | B, D (no direct product match) |

---

## 2. Track-by-track deep analysis

### Track A — Expense Claim Checker (LLM / RAG)

**Real-world problem (2026):**
- Manual T&E review is slow (~20 min per report). Human auditors only sample, while AI tools audit 100%.
- The threat has shifted: AI-generated fake receipts reportedly make up **~71% of flagged expense fraud by mid-2026** (ChatFin, 2026), and SAP Concur says it now flags **about 1 in 100 receipts**.

**Existing products:** SAP Concur Detect, AppZen (audits every line, flags AI-generated receipts, split expenses, inflated amounts), Brex and Ramp (auto-approve in-policy spend), Expensify Concierge.

**Where they fall short:** detecting fabricated receipts and explaining decisions to auditors.

**Fit with the brief:**
- ✅ No training needed. Strong ValueHealth parallel (document intake + rule checking).
- ⚠️ **The policy is just a few numeric rules** (meal cap, cab after 9 pm, hotel approval). A plain Python rules script nearly solves it, so **the gap over a simple baseline is small**, and 35% of the score is that gap.
- ⚠️ The hard 2026 problem, fake-receipt detection, needs ML or forensics we can't do well in a day.
- ⚠️ RAG over a 2-page policy is hard to justify ("why vector search for 2 pages?"). That's a likely judge question.
- **Ceiling:** solid but ordinary. Likely to look like "OCR + if-statements".

### Track B — Food Delivery Time Prediction (classical ML)

**Real-world problem:** wrong delivery estimates drive cancellations and complaints. This is a core optimisation for Swiggy, Zomato and DoorDash, which run large in-house ML teams on it.

**Fit:**
- ❌ **Requires training** (baseline regression, ≥2 models, tuning). Fails the gate.
- Synthetic data also traps us: the model only "learns" the formula we wrote, which judges mark down as "unrealistically easy data".
- No ValueHealth product link.

### Track D — Pharmacy Demand Forecasting (time series)

**Real-world problem:** this one is real and important. Over-ordering wastes expiring medicines, under-ordering leaves patients without them, and stock-outs hide true demand (censored sales).

**Fit:**
- ❌ **Requires forecasting models** (≥2 approaches plus prediction bounds). Fails the gate.
- Most compute-heavy track (4M rows) and the hardest to do honestly in 7 hours.

### Track E — Patient Record Matching (entity resolution)

**Real-world problem:** this is the most healthcare-specific track and very real:
- An average **8–12% duplicate-record rate** in EHRs (up to 15–16% in large systems, per RAND)
- ~**$96 per duplicate** to fix
- ~**33% of denied claims** linked to patient misidentification (~$1.5M per hospital per year)
- **4%** of duplicates harm clinical care

**Existing products:** EMPI vendors such as Verato and NextGate, and open-source Splink (probabilistic matching).

**Fit:**
- ✅ Strong ValueHealth domain match. Deep database story (pg_trgm, blocking indexes).
- ❌ **Level 2 explicitly says "Train a pairwise classifier".** That breaks our constraint. Skipping it means finishing at Level 1, which caps the score.
- ⚠️ Pairwise F1 on our own synthetic data is easy to inflate, so judges will look closely at realism.
- **Verdict:** best choice *if* we were willing to train a small logistic regression. We aren't, so it's out.

### Track C — Customer Support Resolution Agent (LLM agent + tools)

**Real-world problem (2026), the most current of the five:**
- **Adoption is huge but reliability isn't there yet.** AI agents in service organisations went from 39% to 66% adoption between 2025 and 2026 (Salesforce State of Service). 91% of service leaders feel pressure to deploy AI (Gartner, Feb 2026). Gartner predicts agentic AI will resolve 80% of common issues by 2029.
- **But agents fail when it costs money.** In Sierra's τ-bench retail benchmark (this exact task), GPT-4o solved <50% of tasks and **pass^8 was <25%**: the same agent rarely gets the same case right 8 times in a row. Vendor "resolution rates" (Fin 76%, Decagon 50–80%) are self-reported, and production often falls well below demos.
- **Companies are legally liable for what their bot says or does.** *Moffatt v. Air Canada* (2024): the tribunal rejected "the chatbot is a separate entity" and made the airline honour the bot's invented refund policy. Cursor's support bot invented a policy (2025). DPD's bot was manipulated into misbehaving (2024).
- **Customers actively game refunds.** Appriss Retail 2026: of **$706B** in US returns, **$100B (14.2%) is preventable fraud and abuse**, and abuse costs about 6× more than outright fraud. 45% of shoppers say it's OK to "bend the rules" on returns (NRF).

**So the current phase of the problem is not "can an AI chat?" It's: can an AI agent take money-moving actions that are policy-correct, consistent every time, and safe against manipulation, and hand off to a human when it should?** That is exactly what Track C grades: exact match on action, amount and escalation, with "an unauthorised refund counts as an error whatever the reply says."

**Existing products:** Sierra, Decagon, Intercom Fin, Zendesk AI Agents, Salesforce Agentforce.

**Where they still fall short:**
- Reliability (pass^k)
- Policy drift and invented policies
- Prompt injection and social engineering
- Auditability of every action

**Fit:**
- ✅ No training.
- ✅ Matches ValueHealth's Call Centre Automation and "AI-Led, Human-Assured" escalation philosophy.
- ✅ Richest database story of all tracks: transactions, idempotency, CHECK constraints, row locks, partitioning.
- ✅ Biggest, most explainable gap over baseline.

---

## 3. Scorecard (our judgement, 1–5 per criterion; the gate is applied first)

| Criterion (weight) | A Expense | B Delivery | C Support Agent | D Pharmacy | E Matching |
|---|---|---|---|---|---|
| **Gate: no training** | ✅ | ❌ | ✅ | ❌ | ❌ (L2 needs a classifier) |
| Sealed-test gain over baseline (35%) | 3.0 | – | **4.5** | – | – |
| Approach & data reasoning (25%) | 3.5 | – | **5.0** | – | – |
| Eval & error analysis (20%) | 3.5 | – | **5.0** | – | – |
| Code/docs/repro (20%) | 4.0 | – | 4.0 | – | – |
| **Rubric-weighted estimate** | **~69 / 100** | – | **~92 / 100** | – | – |
| ValueHealth alignment | 5 | 1 | 4.5 | 3 | 5 |
| Real-world urgency in 2026 | 4 | 3 | **5** | 4 | 4 |
| Feasibility in 7 h | 4 | – | 3.5 | – | – |
| Interview leverage (LLM + SQL + DB fundamentals) | 3.5 | – | **5** | – | – |

**Why A scores lower on the 35% criterion:** a deterministic rules baseline already gets most expense claims right, so even a perfect system shows a small improvement. In C, a keyword baseline and an LLM-only agent both fail visibly on exceptions, ambiguity and manipulation. Our design fixes those cases, which produces a large, defensible gap.

**The honest trade-off:** C has more moving parts than A (agent loop, tools, 170 scenarios), so it's riskier to finish. Section 5 handles that.

---

## 4. The better way to solve it: our approach for Track C

Most products, and most hackathon teams, will put the policy into a prompt and let the LLM decide. τ-bench and the Air Canada case show that's the failure mode. Our design separates **understanding** (LLM) from **deciding** (code) from **acting** (guarded database writes), the same "AI-Led, Human-Assured" split ValueHealth sells:

```
            UNTRUSTED                    TRUSTED (code)                    ENFORCED (DB)
Customer ──► LLM Interpreter ──► Read tools ──► Policy Engine ──► Guarded Write Tools ──► Postgres
 message     (structured output:  (orders,       (policy-as-code,   (idempotency key,        (CHECK refund<=paid,
             intent, order ref,    shipments,     versioned YAML,    amount limit,            UNIQUE idempotency,
             item, claimed facts)  refunds)       returns action +   pre-dispatch check,      action + audit row
                    │                             amount + rule_id   SELECT … FOR UPDATE)     in ONE transaction)
                    │                             + escalate?)
                    └─ ambiguous? ──► ask clarifying question          over limit / low confidence ──► Human review queue
                                                                                         │
                                                         LLM writes the reply ◄──────────┘ grounded only in the decision record
```

**Five design principles (each one is an interview talking point):**

1. **Policy-as-code, not policy-in-prompt.** Every numbered rule is a tested function plus YAML config. The kickoff policy changes become a config edit plus new tests, with no prompt surgery.
2. **Facts only from tools.** The LLM never states an order status or amount it didn't receive from a tool. Replies are generated from the decision record, so the bot cannot invent a policy (the Air Canada and Cursor failure).
3. **Untrusted input can't steer control flow.** Customer text is treated as *data*: the LLM extracts fields from it, and the policy engine has no input for "my manager approved it". Hidden instructions have nothing to hijack. This follows the control/data separation used in current prompt-injection defences (e.g. DeepMind's CaMeL pattern, 2025).
4. **Defence in depth on money.** The policy engine limits the amount, the write tool checks it again, and Postgres CHECK and UNIQUE constraints are the last line. Double refunds are impossible even under concurrent requests (row lock, tested).
5. **Human-assured escalation.** Over-limit amounts, low-confidence extraction and policy conflicts go to a review queue with a reason, matching ValueHealth's philosophy and the metric's escalation field.

**Baselines (the 35% criterion needs a visible gap):**

| System | What it is | Expected weakness |
|---|---|---|
| B0 Keyword rules | Regex intent + fixed refund rule, no LLM | Fails ambiguity, multi-item, exceptions |
| B1 LLM-only agent | Same tools, policy pasted in prompt, LLM decides | Fails manipulation, amount arithmetic, consistency |
| **Ours (hybrid)** | Design above | Target: highest exact-match, **zero unauthorised refunds** |

**Evaluation, done like the industry does it (τ-bench style):**
- Score by **final database state** (action, amount, escalation), not by how the reply reads.
- Report **accuracy per scenario category**: normal, exception, ambiguous, pushy, hidden-instruction, mid-conversation change, over-limit, post-dispatch.
- Report the **unauthorised-refund rate** (target 0) and **pass^k** over repeated runs for reliability.
- Write up the **error analysis by root cause**: extraction error, policy gap, tool error, or LLM reply error.

---

## 5. Risks of choosing C, and how we neutralise them

| Risk | Mitigation |
|---|---|
| More moving parts than A | Strict levels: L1 lookup → L2 policy engine and actions (works without any LLM!) → L3 LLM interpreter, eval, ship. The policy engine is useful even if the LLM part slips |
| Free-tier rate limits (170 scenarios) | Only 1–2 LLM calls per scenario (extract + reply). Cache responses on disk keyed by prompt hash. Gemini Flash primary, Groq fallback |
| LLM non-determinism | temperature 0, schema-validated output, decisions in code. Report pass^k honestly |
| Writing 170 realistic scenarios | Template-based generator over real DB rows (correct labels come from the policy engine's *spec*, reviewed by humans), plus ~30 hand-written adversarial ones. **Seal the test set in hour 1** |
| "Data too easy" | Deliberate traps: wrong or missing order IDs, multi-item orders, window edge (day 30 vs 31), category exceptions, tier upgrades, already-refunded, over-limit, post-dispatch address change, fake manager approval, injected instructions, mid-conversation change |

---

## 6. Recommended stack (2026)

Python 3.12 + **uv** · **FastAPI** (OpenAPI, `/health`, `/version`) · **PydanticAI** (typed tools, validated structured output, provider-agnostic) · **Gemini Flash** free tier, **Groq** fallback (Llama 3.3 70B / GPT-OSS), optional **Ollama** local · **PostgreSQL 17** in Docker Compose, **psycopg 3** (parameterised queries only) · Faker + numpy (single seed) · **pytest** + **ruff** + GitHub Actions · optional Streamlit chat UI · deploy on Render or Hugging Face Spaces.

## 7. Ownership (3 members, commit history must show it)

| Member | Owns |
|---|---|
| M1 Data & DB | compose, schema + constraints, seed generator, indexes + EXPLAIN ANALYZE, partitioning, concurrency test, DATA.md |
| M2 Policy & Actions | policy document + YAML, policy engine, guarded write tools, idempotency, rule unit tests |
| M3 Agent, Eval & API | scenario generator + sealing, LLM interpreter, baselines, eval harness, FastAPI, docs/, AI_USAGE.md, deploy |

---

## Sources

- ValueHealth AI home page — valuehealthai.com
- Sierra τ-bench paper and explainers — taubench.com; openreview.net/forum?id=roNSXZpUDN; honeyhive.ai/learn/tau-bench
- Air Canada chatbot ruling — Cloud Security Alliance; AI Incident Database #639; rework.com AI customer service risks
- Return fraud — Appriss Retail 2026 Total Retail Loss Benchmark; NRF 2025 Retail Returns Landscape
- AI agent adoption — Gartner (Mar 2025, Feb 2026); rework.com "Best AI agents for customer service 2026" (Salesforce, Zendesk data)
- Expense fraud — data-basics.com 2026 review; SAP Concur blog; ChatFin 2026 guide
- Patient matching — PMC4832129 (AHIMA MPI study); AHIMA PIM white paper; FierceHealthcare
- Free LLM tiers — openrouter.ai and ianlpaterson.com free LLM API comparisons (2026)
