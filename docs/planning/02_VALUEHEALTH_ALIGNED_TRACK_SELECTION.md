# ValueHealth-Aligned Track Selection (v3)

> **This supersedes the recommendation in `01_TRACK_ANALYSIS_AND_SELECTION.md`.**
> v2 picked C using a generic rubric view. This version looks at the tracks **from ValueHealth's own perspective**, based on their full public site (4 segment pages + 10 articles, read 2026-12-14).
> Constraint update from the team: **exclude forecasting (D)**. Classical "normal" ML models are now allowed, so **A, B, C and E** are all in scope.

---

## 1. What ValueHealth actually does (from their own pages)

**Business:** AI for **pharma Patient Support Programs (PSPs)**, serving pharma companies, hubs, providers and specialty pharmacies. CEO Neil Raja. Platforms include Medivo 360 (end-to-end PSP) and Patient Nexus (Salesforce). Case studies: Regeneron, Ipsen.

**Products:**

| Product | What it does, in their words |
|---|---|
| **Document Intake Automation** | "AI-powered information extraction · document validation and completeness checks · automated case creation and task routing · **human review of exceptions**" |
| **eBV** (benefit verification) | "Initial benefit **verdict in seconds** → Summary of Benefits in 2–4 h → **next best action**" |
| **ePA** (prior authorization) | Surface payer criteria, route missing information to the prescriber, track status, "route missing information and exceptions for human review" |
| **ePAP** (patient assistance) | "Document intake and **income screening against program rules** · **incomplete or low-confidence cases go to trained human reviewers** · apply program rules more consistently" |
| **Call Centre Automation** + **AI Quality & Audit Coach** | Voice AI agents. A Quality Agent evaluates **100% of calls** (vs 2–5% manual QA) against criteria, with **timestamp evidence** |
| RCM AI Agents | Intake, eligibility, coding and pricing for providers |
| Data Platform Integration | "Patient, payer, provider and pharmacy data live in separate systems … no single view of the patient" |

### The pain points they keep coming back to
1. **Incomplete documents:** *"In one Patient Assistance Program, **84% of initial applications were incomplete**, and obtaining the missing information took **an average of 8 days**."*
2. **"Verified" isn't actionable:** a verdict without the reason and next step creates hidden rework. *"The real cost … is making the response actionable."*
3. **Rework and repeated touches:** each case is picked up again and again because context, status and ownership don't travel with it.
4. **Rules change constantly:** *"Enrollment criteria change. Assistance rules change. Payer requirements change."* They sell "rules-driven workflows" and "program-level configurability".
5. **Governance gap:** *"Only **16.4%** of AI-using organizations had fully documented processes for monitoring models."* *"If a score cannot be explained, it will not earn trust."* They need audit trails and traceable evidence.
6. **Fragmented identity and data** across patient, payer, provider and pharmacy systems.

### Their operating philosophy (the hiring lens)
> **"AI-Led. Human-Assured."** · **"Automate the predictable. Escalate the uncertain."** · **"AI should remove the search, not the safeguards."** · "Every faster decision still needs a human in the loop."

**The pattern they sell, repeated across almost every product:**
`Unstructured document → AI extraction → completeness / validity check → apply program rules → verdict + reason + next best action → auto-progress the clear cases, route the uncertain ones to a human → audit trail`

---

## 2. Mapping each eligible track to ValueHealth's work

| | **A — Expense Claim Checker** | **B — Delivery Time** | **C — Support Agent** | **E — Record Matching** |
|---|---|---|---|---|
| What the track does | Read bills → check numbered policy → approve / reject / **needs more info** + cite rule + audit | Regress delivery minutes | Agent looks up orders, applies refund policy, acts, escalates | Link records from many sources into one patient + review queue |
| ValueHealth product it mirrors | **Document Intake + ePAP + eBV verdict→NBA**, almost 1:1 | None | Call Centre Automation (voice agents) | Data Platform Integration / "single view of patient" |
| Their pain points it hits | **#1 incomplete docs (needs-more-info), #2 verdict + reason + next action, #4 rules change (kickoff adds rules), #5 audit / explainability** | – | #5 governance, escalation | #6 fragmented identity |
| Domain closeness | Same workflow, different documents (bills instead of PAP forms) | None | Retail refunds, not patient access | **Healthcare-native** (patients, insurance member no.) |
| Uses Gen-AI (their product focus) | ✅ LLM extraction + rule retrieval | ❌ | ✅ agent | ❌ mostly classical (classifier) |
| Model type | LLM, no training | Regression (training) | LLM, no training | Classical classifier (logistic / GBM), now allowed |
| Interview story for a ValueHealth panel | "We built your ePAP pattern: intake → rules → verdict → human review" | Weak | "We built a safe call-centre agent" | "We built the identity layer under your PSP data" |
| **ValueHealth fit** | **★★★★★** | ★ | ★★★½ | ★★★★ |

### Why each one lands where it does

- **A, best fit.** Every element of Track A appears in ValueHealth's product copy:
  - "needs more info" is their #1 pain (84% incomplete)
  - "cite the rule relied on" is their explainability demand
  - an "audit record" is their governance demand
  - "duplicate bills" are their repeated submissions
  - the kickoff "2–3 new rules added" is their "rules change constantly"
  - routing unclear claims to a human is "Escalate the uncertain"

  A ValueHealth judge reading this repo sees *their own product built by interns in a day*.
- **E, strong second.** It's their domain (patients, insurance, multiple sources) and their "connect the data" layer. But it's mostly classical ML with little Gen-AI, and their products are marketed as Gen-AI. Synthetic F1 is also easy to inflate, which judges distrust.
- **C, third.** It mirrors their contact-centre automation and governance ideas. But the actions are retail refunds, which is further from patient access, and it has the most moving parts.
- **B, out.** No link to their business.

### Revisiting my earlier concern about A (small gap over baseline)
In v2 I marked A down because "a rules script nearly solves it." That assumed **clean** bills. The track itself demands *messy* bills ("missing fields, unclear totals, duplicate bills"), and the data rules penalise easy data. With realistic messy documents:
- the baseline breaks on **extraction**: regex can't reliably find the total among subtotal, tax, tip and a "Rs." vs "₹" amount, nor a missing GST number or ambiguous dates
- it breaks on **completeness**: it can't tell "missing" from "hard to find"
- it breaks on **cross-claim rules**

That is the same place ValueHealth's real value sits: turning a messy document into a confident, decision-ready record. **The gap over baseline is real, provided our data is honestly messy.**

---

## 3. Decision

### **Pick Track A, framed the way ValueHealth builds products.**
Runner-up: **Track E.** Choose it instead only if the team would rather build classical-ML entity resolution than LLM document intake.

We do **not** change the scenario. Judges grade expense claims, and the spec must be met exactly. We change the **architecture and framing** so it reads as a production intake-and-decision engine: the pattern behind Document Intake, ePAP and eBV.

---

## 4. Our problem statement (ValueHealth-style)

> ### "Intake-to-Decision: an AI-led, human-assured claim adjudication engine"
>
> **Problem.** Finance reviewers hand-check every expense claim: they read messy bills, hunt for missing fields, re-check policy and chase employees for documents. Most delay isn't the decision itself. It's **incomplete submissions, unexplained verdicts and repeated touches**: the same pattern ValueHealth sees in patient-assistance programs, where 84% of applications arrive incomplete and take 8 days to fix.
>
> **Goal.** For every claim, produce a **decision-ready verdict**: *approve / reject / needs more info*, the **policy rule number** relied on, a one-line reason, and the **next best action** (e.g. "Ask employee for hotel prior-approval email (Rule 4.2)"). Auto-approve only the clear cases and route the uncertain ones to a human reviewer with a reason. Every decision is traceable.
>
> **Success measures.**
> - **Decision accuracy** on our sealed test set vs two baselines (regex + rules; LLM-only)
> - **Rule-citation accuracy**
> - **Needs-more-info precision/recall** (their #1 pain)
> - **Straight-through rate at zero false approvals** ("automate the predictable, escalate the uncertain")
> - Per-field **extraction accuracy**
> - Query-plan evidence for every index

### Architecture (each box is a ValueHealth product idea)

```
Bill (PDF/text) + claim form
   │
   ▼
1. INTAKE / EXTRACT        LLM structured output → vendor, date, amount, category, GST
   (Document Intake)       + per-field confidence + source snippet (provenance)
   │
   ▼
2. VALIDATE / COMPLETENESS deterministic checks: missing GST, unclear total, date outside trip,
   ("84% incomplete")      low-confidence field → NEEDS_MORE_INFO with the exact missing item
   │
   ▼
3. POLICY ENGINE           numbered rules as versioned config (YAML) + tested code;
   (ePAP "program rules")  cross-claim rules in SQL (SUM() OVER (PARTITION BY employee, day));
                           duplicate check via unique index; rule text retrieved by
                           Postgres full-text search for the citation
   │
   ▼
4. VERDICT + NEXT ACTION   decision · rule_id · reason · next_best_action
   (eBV "verdict → NBA")
   │
   ├── clear & confident ──► auto-decision
   └── uncertain/conflict ─► HUMAN REVIEW QUEUE with reason     ("Human-Assured")
   │
   ▼
5. AUDIT                   decision + audit row in ONE transaction; raw extraction as JSONB
   (governance, 16.4%)     with GIN index; rule-set version stored on every decision
```

**Why this wins with this specific panel:**
- It's the pattern they ship, so the deep-dive interview becomes a conversation about *their* product.
- The kickoff requirement ("2–3 new rules") becomes a YAML edit plus tests, which proves their "program-level configurability" point live.
- It shows governance (rule version, provenance, audit) that most hackathon teams skip.
- It uses Gen-AI where it adds value (messy documents) and deterministic code where trust matters (money decisions).

### Data we generate (must be realistic and messy)
- ~100 claims (**sealed test ≥30, committed in hour 1**) with bills as text and PDF. Includes:
  - multiple amounts per bill, missing GST, blurry or garbled OCR text, ₹ / Rs / INR variants
  - dates outside the trip, duplicate bills, split meals across one day
  - late-night vs daytime cabs, hotel over cap with and without an approval note
- A 2-page numbered policy written like a real PAP / reimbursement policy
- A 50,000-row claims history (seeded) for indexing and partitioning evidence

### Stack
Python 3.12 + uv · FastAPI (`/health`, `/version`, `/claims`, `/review-queue`) · Gemini Flash free tier (Groq fallback) with Pydantic structured output · pdfplumber / pypdf for PDF text · PostgreSQL 17 (Docker) with full-text search, JSONB + GIN, and window functions · pytest + ruff + GitHub Actions · optional Streamlit reviewer UI (queue + one-click approve) · deploy on Render or Hugging Face Spaces.

### 3-person split
| Member | Owns |
|---|---|
| M1 Data & DB | bill and claim generator (messy), sealed split, schema + constraints, history seed, cross-claim SQL, duplicate index, EXPLAIN ANALYZE, partitioning, DATA.md |
| M2 Intake & Validation | PDF/text parsing, LLM extraction with confidence + provenance, completeness checks, regex baseline, extraction accuracy eval |
| M3 Policy, Decision & API | policy doc + YAML rules, policy engine + NBA, review queue, audit transaction, FastAPI, eval harness, docs, AI_USAGE.md |

---

## 5. If the team picks the runner-up (Track E), here's its framing

> **"One patient, one record: the identity layer under a Patient Support Program."**
> Link records from clinic, lab, pharmacy and payer sources:
> - normalise fields, block candidates with pg_trgm and phonetic keys
> - score pairs with a **logistic-regression / gradient-boosted classifier** on similarity features
> - group with connected components, keeping twins and family members apart
> - route uncertain pairs to a human review queue with the reason
>
> This mirrors ValueHealth's "patient, payer, provider and pharmacy data live in separate systems" problem. Weakness for this panel: little Gen-AI, and synthetic F1 is easy to inflate.

---

## Sources (ValueHealth pages read in full)
valuehealthai.com: home · /pharma/ · /hub/ · /provider/ · /specialty-pharmacy/ · /why-does-a-case-need-multiple-touches/ · /the-hidden-cost-of-a-verified-benefit-verification/ · /patient-access-delays-beyond-payer-approvals/ · /patient-support-program-automation/ · /patient-access-workflow-automation/ · /end-to-end-psp-platform/ · /rethinking-call-center-quality-automation/ · /patient-services-crm/ · /pharmaceutical-commercialization-patient-support/ · /ai-software-development-patient-support/
