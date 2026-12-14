# ValueHealth AI — AI/ML Intern Hiring Hackathon: What They Expect

> Source: `AI_ML_Intern_Hiring_Hackathon___Value Health.pdf` (master brief, 15 pages) + 5 per-track PDFs (5 pages each).
> **The per-track PDFs are the newer version and override the master brief where they differ** (see §2).

---

## 1. The event in one screen

| Item | Detail |
|---|---|
| Who | ValueHealth AI hiring ~10 AI/ML interns from Amrita |
| Format | Teams of 3, **one day**, ~7 h build time, pick **1 of 5 tracks** by **10:15**, no switching |
| Code freeze | **18:00** — only commits on `main` before 18:00 count |
| Submission | **GitHub repo only** (code + docs + predictions file). No zips, Drive links, demos |
| What's tested | Can the team **ship a working ML/LLM solution in a day using AI coding agents** — with judgement |
| Funnel | Announcement (evening before) → Hackathon → Script + repo review → top 7–8 teams (~20–25 students) → 45-min F2F interview → ~10 offers |
| Kickoff surprise | A **new requirement** per track + **one data-layer change** for all tracks, announced at 09:00 |

**Core philosophy (their words, paraphrased):** "Shipping with AI agents means breaking the problem down, directing the agent, checking its output, catching its mistakes, and delivering something that works on data you have not seen. Typing prompts is not enough; *judgement is what we score*."

---

## 2. CRITICAL: Track PDFs changed the rules vs. the master brief

| Topic | Master brief (older) | Track PDFs (newer — follow these) |
|---|---|---|
| Data | Organisers give dev set at kickoff, hidden test at 17:00 | **No data provided. Bring/generate your own** (public licensed or seeded synthetic) |
| Test set | Hidden labels held by judges | **You seal your own test set before any tuning**; commit split script + seed; judges check commit history |
| Scoring of results (35%) | Rank vs. other teams on hidden test | **Metric vs. your own baseline** + **soundness of split** (sealed first, no leakage). Judges compare *rigour and improvement over baseline*, not raw numbers |
| Extra doc | — | **`DATA.md`** required (source/licence or generation method, size, fields, gaps/biases, split method) |
| Realism | — | "Realistic beats perfect" — unrealistically easy data **scores lower** |
| Starter repo | Baseline notebook, compose, schema | **Code & docs templates only** — you write your own docker-compose + schema |

**Implication:** a big chunk of the day is *building a realistic dataset + sealed test set*. Commit the test split **early** (first hour) so history proves it was sealed before tuning.

---

## 3. Scoring rubric (100 points)

| Criterion | Weight | What wins it |
|---|---|---|
| Results on **own sealed test set** | **35%** | Metric clearly beats a **simple/naive baseline**; split sealed before tuning (commit timestamps!), seed + split script committed, no leakage; judges re-run eval from README |
| Approach, ML & data reasoning | **25%** | Sensible method explained in README *and visible in code*; realistic data; schema/index/storage choices justified against the actual queries |
| Evaluation & error analysis | **20%** | Honest self-measurement; knows where/why it fails; **EXPLAIN ANALYZE before/after** for every index/partition claimed |
| Code quality, docs, reproducibility | **20%** | Runs from README on fresh clone (data + schema + seed); tests; no secrets; health + version endpoints; `docs/` matches code; deployed URL = plus |

Judges fully review only the **top half per track** (by script score) + mentor-flagged teams, ~20 min/repo, each criterion scored 1–5. Mentors' notes on **how we work, debug and direct AI agents, and who does what** go to judges.

---

## 4. Mandatory deliverables checklist (all tracks)

1. Repo from starter template by 10:15; link submitted; public or shared
2. **Commits from every member, own GitHub account, throughout the day** (used to shortlist individuals)
3. **Predictions file** for sealed test set in template format
4. **Data + DB scripts**: generation script, split script with seed, schema, load, index/partition migrations — **one command** (e.g. `docker compose up` / `make all`)
5. **`docs/`**: architecture, data model (index + partition rationale), API reference, evaluation & error analysis, runbook (setup/run/test/deploy/troubleshoot), known limitations
6. **Production basics**: pinned deps, `.env.example`, no secrets in repo/history, automated tests, `/health` + `/version` (commit SHA + model version)
7. Deployed URL (optional, plus) at top of README, must serve last pre-18:00 commit
8. **README.md**: approach, URL, how to run, dev results, limitations, schema/index rationale + query plans, **who built what**
9. **AI_USAGE.md**: tools used + **3 places the AI agent was wrong and how we caught it**
10. **DATA.md**: source/generation, size, fields, gaps, sealed split method

## 5. Data-layer expectations (Core = expected, Stretch = bonus)

- **Choose & justify store** (Postgres/SQLite/Mongo/Redis/DuckDB) against access patterns — no SQL/NoSQL preference
- **Lean model**: only needed tables, PK/FK, NOT NULL, CHECK; no speculative columns
- **Evidence over assertion**: EXPLAIN ANALYZE before/after on the large history table; **unused habit indexes count against you**
- **Reproducible**: schema/seed/index scripts in repo, one command
- SQLite OK except partitioning → use **PostgreSQL in Docker**

## 6. Production-grade expectations

- **Core**: input validation, graceful errors, decision logging, **parameterised queries only**; env-var config; pinned deps; tests for core logic + API smoke test (one command); OpenAPI docs + `/health` + `/version`; README + docs/ verified against code (AI-written docs that lie are marked down)
- **Stretch**: Dockerfile + compose service, GitHub Actions lint+test; free-tier deploy (Render/Railway/Fly/HF Spaces/Streamlit)

## 7. Rules that bite

- One track per team; no sharing between teams; similarity checks → disqualification
- Any public library / open-source model / **free-tier LLM API**, own keys; no cloud credits provided
- Every member must **explain, change or debug** their own code in F2F. "The AI wrote it" is not an answer
- Laptop: Python ≥3.10, Git, AI tools, Docker or local Postgres

## 8. Face-to-face interview (45 min) — prepare for this from day one

| Part | Time | Content |
|---|---|---|
| Hackathon deep dive | 15 min | Walk through *your own* commits, trade-offs (schema/index), production story, "what with another day" |
| Fundamentals | 20 min | Python; ML basics (train/val/test, overfitting, metrics); **LLM basics (prompting, RAG, evaluating outputs)**; SQL (joins, GROUP BY, **window functions**); DB (what an index does, **when it hurts**, partitioning, SQL vs NoSQL) |
| Motivation & fit | 10 min | Why AI/ML, how you learn, availability |

## 9. Day schedule

| Time | What |
|---|---|
| 08:30–09:00 | Check-in |
| 09:00–09:45 | Intro, track walkthrough, **new requirement announced** |
| 09:45–10:15 | Create repo from template, add members, submit link, **track locked 10:15** |
| 10:15–13:00 | Build |
| 13:00–13:45 | Lunch |
| 13:45–18:00 | Build (17:00 test release is moot now — we seal our own) |
| 18:00 | **Code freeze** |

## 10. Our winning principles (derived)

1. **Seal the test set in the first commit hour** — it's 35% and judges read commit timestamps.
2. **Always ship a dumb baseline first**, then beat it — score is *improvement over baseline*.
3. **Realistic, messy data** with documented assumptions — easy data loses points.
4. **Every index backed by EXPLAIN ANALYZE** before/after; drop unused ones.
5. **One-command reproducibility** on a fresh clone — test this ourselves at ~17:00.
6. **Split ownership by module** so each member's commits tell a clear story for the F2F.
7. **Log AI mistakes as they happen** → AI_USAGE.md writes itself.
8. Build for the **kickoff surprise**: config-driven rules/policy, additive migrations.
