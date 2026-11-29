.PHONY: help up down logs migrate lint fmt test test-unit rebuild-derived web web-lint web-test

help:  ## Show available targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

up:  ## Start Postgres, Redis and the API
	docker compose up -d --build --wait

down:  ## Stop the stack
	docker compose down

logs:  ## Tail API logs
	docker compose logs -f api

migrate:  ## Apply database migrations inside the API container
	docker compose exec api alembic upgrade head

lint:  ## Ruff + mypy strict + architecture contracts
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports

fmt:  ## Auto-format
	cd backend && uv run ruff check --fix . && uv run ruff format .

test:  ## All backend tests (integration tests need Docker)
	cd backend && uv run pytest

test-unit:  ## Unit tests only
	cd backend && uv run pytest -m "not integration"

rebuild-derived:  ## Drop and rebuild derived data from raw, offline (FROM=2015-01-01)
	cd backend && uv run copilot rebuild --from $(or $(FROM),2015-01-01)

web:  ## Start the web app on :5173 (proxies /v1 to the API on :8000)
	cd frontend && npm run dev

web-lint:  ## ESLint + TypeScript strict
	cd frontend && npm run lint

web-test:  ## Frontend unit tests (Vitest)
	cd frontend && npm test
