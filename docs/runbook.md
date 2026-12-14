# Runbook

## Run it

**One command (Docker):**

```bash
cp .env.example .env        # set POSTGRES_PASSWORD; optionally GEMINI_API_KEY
docker compose up --build   # Postgres + API; schema, policy, 50k history and indexes load on start
```

Open http://localhost:8000 for the reviewer console, http://localhost:8000/docs for the API.

**Local development:**

```bash
uv sync                      # Python 3.12, pinned by uv.lock
docker compose up -d db      # Postgres 17 on localhost:5433
uv run claimlens setup       # schema, policy rules, employees, 50k history (COPY), indexes, VACUUM ANALYZE
uv run claimlens serve       # http://127.0.0.1:8000
uv run pytest -q             # 74 tests (DB tests are skipped if Postgres is not reachable)
```

## Choosing the LLM

| `LLM_PROVIDER` | What happens |
|---|---|
| `ollama` (default) | local model, `OLLAMA_MODEL=qwen3:4b`. `ollama pull qwen3:4b`, then `ollama serve`. |
| `gemini` | needs `GEMINI_API_KEY`; `GEMINI_MODEL=gemini-flash-latest`. Free tier works (keep the key in `.env`, never commit it). |
| `none` | regex reader only (baseline B1 behaviour). |

Every LLM answer is cached in `data/llm_cache/`, keyed by the hash of provider, model, prompt version and bill text.
The cache is committed, so **the reported predictions reproduce without any LLM or API key**. If the LLM
is unreachable for a new bill, the claim falls back to the regex reading and goes to human review
(`llm_unavailable`).

## Reproduce the evaluation

```bash
uv run claimlens predict --split dev --system majority     # B0
uv run claimlens predict --split dev --system regex        # B1
uv run claimlens predict --split dev --system llm_judge    # B2 (needs the LLM or the cache)
uv run claimlens predict --split dev --system claimlens    # the product
uv run claimlens evaluate --split dev                      # table + predictions/metrics_dev.json
uv run python -m claimlens.evaluation.extraction_eval --extractor llm -v   # per-field extraction accuracy, dev
```

The test split was run **once**, after the system was frozen (see `docs/evaluation.md`). The same commands
with `--split test` reproduce it from the cache.

## Change the policy (kickoff rules)

1. **A threshold changes** (cap, window, hard cap): edit `policy/rules.yaml` `params`, bump `version`,
   then run `claimlens setup` (it upserts rules by version).
2. **A new rule:**
   - add it to `policy/rules.yaml` (id, title, `on_fail`, text, `next_action`) in check order;
   - add the check to `policy/engine.py::decide` at the same position;
   - add a test in `tests/test_engine.py`;
   - add the sentence to `policy/POLICY.md`.
   Old decisions keep pointing at the old `(policy_version, rule_id)` through the foreign key.
3. **A new field is needed from the bill:** add it to `BillFields`, the LLM `SCHEMA` and prompt, the
   regex reader, and the grounding check in `verify.py`. Bump `PROMPT_VERSION` so the cache is not reused.
4. **A data-layer change** (new column or index): add the DDL to `db/schema.sql` / `db/indexes.sql`
   (idempotent `IF NOT EXISTS`), add a case to `explain.py` if it is an index, then run `claimlens explain`.

## Operations

| Task | Command |
|---|---|
| Health | `curl localhost:8000/health` |
| Which code/model/policy is live | `curl localhost:8000/version` |
| Rebuild the DB from scratch | `uv run claimlens setup --reset` |
| Regenerate the query-plan evidence | `uv run claimlens explain` |
| Clear live claims (keep history) | `uv run python -c "from claimlens import db, repository as r; c=db.connection().__enter__(); r.reset_live(c)"` (or re-run `predict`, which does it) |
| Regenerate the data (deterministic) | `uv run python -m datagen.generate`, then `git diff` must be empty |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `POSTGRES_PASSWORD` error from compose | `cp .env.example .env` and set it |
| port 5433 in use | change the `db` port mapping and `DATABASE_URL` |
| `/health` 503 | `docker compose ps`; is the `db` container healthy? |
| every claim goes to review with `llm_unavailable` | the LLM can't be reached: `ollama serve`, or set `LLM_PROVIDER=gemini` with a key |
| Gemini 402 / 429 | 402 = no credits on that key's project (use a free-tier project); 429 = rate limit (the client retries with backoff) |
