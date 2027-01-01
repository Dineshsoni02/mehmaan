# `make help` lists the commands.
SHELL := /bin/bash
API := cd backend && uv run --env-file ../.env

.PHONY: help setup dev stop check lint types test test-api test-web shots search-model eval-search eval-model links audit secrets reset-db

help: ## Show this list
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 14

setup: ## Install everything, create .env, prepare and seed the database
	git config core.hooksPath .githooks
	python3 scripts/setup_env.py
	cd backend && uv sync --locked
	cd web && npm ci && npx playwright install $(if $(CI),--with-deps) --only-shell chromium
	docker compose up -d --wait db
	$(API) python -m app.cli bootstrap
	$(API) alembic upgrade head
	$(API) python -m app.cli seed

dev: ## Start database, API, worker and web; Ctrl+C stops the apps
	./scripts/dev.sh

stop: ## Stop the database container (data is kept)
	docker compose stop

check: lint types test ## Lint, types and every test

lint: ## Ruff and ESLint
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd web && npm run lint

types: ## mypy and TypeScript
	cd backend && uv run mypy
	cd web && npm run typecheck

test: test-api test-web ## Every test

test-api: ## Python tests against a real Postgres
	docker compose up -d --wait db
	$(API) pytest $(ARGS)

test-web: ## Web unit tests, then browser tests against the real stack
	docker compose up -d --wait db
	cd web && npm test
	set -a && . ./.env && set +a && cd web && npx playwright test $(ARGS)

shots: ## Pictures of every screen, in web/.shots
	SHOTS=1 $(MAKE) test-web ARGS=screenshots

search-model: ## Download the search model, 135 MB, checked by hash (optional)
	$(API) python -m app.ai.embed .models

eval-search: ## Measure menu search at 40 and 400 dishes (no key needed)
	docker compose up -d --wait db
	$(API) env SEARCH_MODEL_DIR=.models python -m evals.run_search $(ARGS)

eval-model: ## Test the real model on the chat cases. COSTS MONEY, needs a key, capped
	docker compose up -d --wait db
	$(API) python -m evals.run_model

links: ## Print the table links of the demo restaurant
	@$(API) python -m app.cli links

audit: ## Known vulnerabilities in dependencies
	cd backend && uv export --quiet --no-dev --no-emit-project --format requirements-txt | uvx pip-audit --disable-pip --require-hashes -r /dev/stdin
	cd web && npm audit --omit=dev --audit-level=high

secrets: ## Scan the git history for secrets (needs gitleaks)
	gitleaks git --redact --no-banner .

reset-db: ## Delete this project's database and seed it again
	docker compose down --volumes
	$(MAKE) setup
