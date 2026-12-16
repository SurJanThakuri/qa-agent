# QA Agent — common tasks. Recipes are kept cmd.exe/sh neutral so they work on Windows and Unix.
UV ?= uv
NPM ?= npm

.PHONY: help install dev demo desktop api web lint typecheck test test-backend test-frontend e2e build ci doctor benchmark migrate

help:
	@echo "make install     - install backend (uv) + frontend (npm) deps and Playwright chromium"
	@echo "make dev         - start API (8000) + dashboard (5173) + demo shop (8765)"
	@echo "make desktop     - run as a desktop app (native window, or --browser)"
	@echo "make demo        - start only the buggy demo shop on :8765"
	@echo "make lint        - ruff + mypy + eslint + tsc"
	@echo "make test        - pytest + vitest"
	@echo "make e2e         - dashboard Playwright end-to-end tests"
	@echo "make ci          - everything CI runs"
	@echo "make doctor      - environment check"
	@echo "make benchmark   - run the agent against the demo shop and write BENCHMARK.md"

install:
	cd backend && $(UV) sync
	cd backend && $(UV) run playwright install chromium
	cd frontend && $(NPM) install

dev:
	$(UV) run --project backend python scripts/dev.py

desktop: build
	$(UV) run --extra desktop --project backend qa desktop

demo:
	$(UV) run --project backend python demo-apps/buggy-shop-web/server.py --port 8765

api:
	cd backend && $(UV) run qa serve --no-frontend

web:
	cd frontend && $(NPM) run dev

migrate:
	cd backend && $(UV) run alembic upgrade head

lint: typecheck
	cd backend && $(UV) run ruff check . && $(UV) run ruff format --check .
	cd frontend && $(NPM) run lint

typecheck:
	cd backend && $(UV) run mypy qa_agent
	cd frontend && $(NPM) run typecheck

test: test-backend test-frontend

test-backend:
	cd backend && $(UV) run pytest -q

test-frontend:
	cd frontend && $(NPM) run test

e2e:
	cd frontend && $(NPM) run e2e

build:
	cd frontend && $(NPM) run build

ci: lint test build e2e

doctor:
	cd backend && $(UV) run qa doctor

benchmark:
	$(UV) run --project backend python scripts/benchmark.py
