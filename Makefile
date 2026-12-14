# Local workflow. Everything also works as plain `uv run claimlens <cmd>`.
.PHONY: up db setup test lint serve predict evaluate explain data

up:            ## one command: Postgres + API in Docker -> http://localhost:8000
	docker compose up --build

db:            ## just the database (for local development)
	docker compose up -d db

setup: db      ## schema, policy, 50k history, indexes
	uv run claimlens setup

test:
	uv run pytest -q

lint:
	uv run ruff check src tests datagen && uv run ruff format --check src tests datagen

serve:
	uv run claimlens serve

predict:       ## all systems on dev (test only once, see docs/runbook.md)
	for s in majority regex llm_judge claimlens; do uv run claimlens predict --split dev --system $$s; done

evaluate:
	uv run claimlens evaluate --split dev

explain:       ## EXPLAIN ANALYZE before/after for every index -> docs/query_plans.md
	uv run claimlens explain

data:          ## regenerate the dataset (deterministic; byte-identical to the committed files)
	uv run python -m datagen.generate
