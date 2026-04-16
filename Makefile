# =============================================================================
# Orbital SIGINT Systems — Makefile
#
# Wraps all common development, testing, building, deployment, and operations
# commands.  Run `make help` for a full list.
#
# Most targets work with a virtualenv OR system-installed Python — they use
# whichever `python`/`pip`/`pytest` is on PATH.  Use `make setup` to create
# a virtualenv from scratch.
# =============================================================================

.DEFAULT_GOAL := help

# Variables (override on command line: make deploy TAG=v0.2.0)
PYTHON       ?= python3
PIP          ?= pip
SSH_USER     ?= pi
API_HOST     ?= localhost
API_PORT     ?= 8768
MASTER_IP    ?= 10.0.20.3
NAMESPACE    ?= orbital-sigint

# Docker
REGISTRY     ?= ghcr.io/orbital-sigint
TAG          ?= latest

# ============================================================
# Help
# ============================================================
.PHONY: help
help: ## Show this help
	@echo ""
	@echo "  Orbital SIGINT Systems — Make Targets"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'
	@echo ""

# ============================================================
# Setup
# ============================================================
.PHONY: setup install install-frontend

setup: ## Create virtualenv and install all dependencies
	$(PYTHON) -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -e ".[dev,sources,orbital,correlation]"
	@echo ""
	@echo "Activate with:  source .venv/bin/activate"

install: ## Install Python dependencies (into active env)
	$(PIP) install -e ".[dev,sources,orbital,correlation]"

install-frontend: ## Install frontend dependencies
	cd frontend/dashboard && npm ci

# ============================================================
# Development
# ============================================================
.PHONY: dev dev-stop migrate migrate-new seed import

dev: ## Start local dev environment (DB + Redis + API + dashboard)
	@echo "Starting PostgreSQL + Redis..."
	docker compose -f infra/docker/docker-compose.dev.yaml up -d postgres redis
	@echo "Waiting for services..."
	@sleep 3
	@echo "Running migrations..."
	alembic upgrade head
	@echo ""
	@echo "Starting API..."
	uvicorn services.api.main:app --host 0.0.0.0 --port $(API_PORT) --reload &
	@echo "Starting dashboard..."
	cd frontend/dashboard && npm run dev &
	@echo ""
	@echo "  API:       http://localhost:$(API_PORT)/docs"
	@echo "  Dashboard: http://localhost:3000"
	@echo ""
	@echo "  Stop with: make dev-stop"

dev-stop: ## Stop local dev environment
	@pkill -f "uvicorn.*$(API_PORT)" 2>/dev/null || true
	@pkill -f "vite" 2>/dev/null || true
	docker compose -f infra/docker/docker-compose.dev.yaml down
	@echo "Stopped"

migrate: ## Run database migrations (alembic upgrade head)
	alembic upgrade head

migrate-new: ## Create new migration (usage: make migrate-new msg="add foo table")
	alembic revision --autogenerate -m "$(msg)"

seed: ## Seed database with initial node records
	$(PYTHON) scripts/setup/seed-nodes.py

import: ## Import historical conflict datasets
	bash scripts/import/run_initial_import.sh

# ============================================================
# Testing
# ============================================================
.PHONY: test test-unit test-security test-integration test-performance test-all test-coverage

test: test-unit ## Run unit tests (default)

test-unit: ## Run unit tests
	pytest tests/unit/ -v --timeout=60 -x

test-security: ## Run security tests (auth, validation, rate limit, headers)
	pytest tests/security/ -v --timeout=60 -x

test-integration: ## Run integration tests (requires DB + Redis)
	pytest tests/integration/ -v --timeout=120 -x

test-performance: ## Run performance tests (requires DB)
	pytest tests/performance/ -v --timeout=120

test-all: ## Run complete test suite
	pytest tests/ -v --timeout=120

test-coverage: ## Run tests with HTML coverage report
	pytest tests/unit/ tests/security/ \
		--cov=services --cov-report=html --cov-report=term-missing \
		--timeout=60
	@echo ""
	@echo "  Coverage report: htmlcov/index.html"

# ============================================================
# Linting
# ============================================================
.PHONY: lint lint-fix lint-frontend lint-rust fmt

lint: ## Run all linters (Python + frontend + Rust)
	ruff check services/ scripts/ tests/
	ruff format --check services/ scripts/ tests/
	@echo "Python lint: OK"

lint-fix: ## Auto-fix Python linting issues
	ruff check --fix services/ scripts/ tests/
	ruff format services/ scripts/ tests/

lint-frontend: ## Lint frontend (ESLint + build check)
	cd frontend/dashboard && npm run lint
	cd frontend/dashboard && npm run build

lint-rust: ## Lint Rust ingestion service
	cd services/ingestion && cargo clippy -- -D warnings
	cd services/ingestion && cargo fmt -- --check

fmt: lint-fix ## Alias for lint-fix

# ============================================================
# Building
# ============================================================
.PHONY: build build-multi build-frontend

build: ## Build Docker images (native arch, local)
	@echo "Building Docker images..."
	docker build -f infra/docker/Dockerfile.api.prod -t $(REGISTRY)/api:$(TAG) .
	docker build -f infra/docker/Dockerfile.sources.prod -t $(REGISTRY)/sources:$(TAG) .
	docker build -f infra/docker/Dockerfile.inference.prod -t $(REGISTRY)/inference:$(TAG) .
	docker build -f infra/docker/Dockerfile.frontend.prod -t $(REGISTRY)/frontend:$(TAG) .
	@echo ""
	@echo "Images built with tag: $(TAG)"
	@echo "Note: Rust ingestion requires: cd services/ingestion && cargo build --release"

build-multi: ## Build multi-arch images (ARM64 + AMD64) and push
	TAG=$(TAG) bash infra/docker/build-all.sh

build-frontend: ## Build frontend for production
	cd frontend/dashboard && npm run build

# ============================================================
# Deployment
# ============================================================
.PHONY: deploy deploy-verify smoke rollback restart

deploy: ## Deploy to Pi cluster (full production deployment)
	bash scripts/setup/deploy-production.sh

deploy-verify: ## Verify cluster deployment health
	bash scripts/setup/verify-deployment.sh

smoke: ## Run smoke test against deployed API
	API_URL=http://10.0.20.5:30768 bash scripts/setup/smoke-test.sh

rollback: ## Rollback to previous Helm revision (interactive)
	bash scripts/setup/rollback.sh

restart: ## Emergency restart all services (no redeploy)
	bash scripts/setup/emergency-restart.sh

# ============================================================
# Documentation
# ============================================================
.PHONY: docs docs-serve docs-build docs-deploy diagrams

docs: docs-serve ## Alias for docs-serve

docs-serve: ## Serve documentation locally (http://localhost:8000)
	mkdocs serve

docs-build: ## Build documentation site
	mkdocs build

docs-deploy: ## Deploy documentation to GitHub Pages
	mkdocs gh-deploy --force

diagrams: ## Render Mermaid diagrams to images
	bash scripts/setup/render-diagrams.sh

# ============================================================
# Operations
# ============================================================
.PHONY: sweep benchmark evaluate case-study train

sweep: ## Trigger a manual ingestion sweep
	curl -sf -X POST http://$(API_HOST):$(API_PORT)/api/v1/sweeps/trigger | $(PYTHON) -m json.tool

benchmark: ## Run performance benchmarks
	$(PYTHON) scripts/evaluation/benchmark.py --all

evaluate: ## Run evaluation on historical data
	$(PYTHON) scripts/evaluation/run_evaluation.py

report: ## Generate final evaluation report (Markdown + JSON)
	$(PYTHON) scripts/evaluation/generate_final_report.py

case-study: ## Run case study analysis (Ukraine 2024 Q1)
	$(PYTHON) scripts/evaluation/run_case_study.py --study ukraine_2024_q1

train: ## Train anomaly detection models and export ONNX
	$(PYTHON) scripts/training/train_anomaly_models.py --export-onnx

# ============================================================
# Security
# ============================================================
.PHONY: security-audit create-key gen-certs deploy-certs

security-audit: ## Run security audit checks
	bash scripts/setup/security-audit.sh

create-key: ## Create API key (usage: make create-key USER=name ROLE=operator)
	$(PYTHON) scripts/setup/create-api-key.py --user "$(USER)" --role "$(ROLE)"

gen-certs: ## Generate TLS certificates for cluster
	bash infra/security/generate-certs.sh

deploy-certs: ## Deploy TLS certificates to cluster nodes
	SSH_USER=$(SSH_USER) bash infra/security/deploy-certs.sh

# ============================================================
# IPFS Archival
# ============================================================
.PHONY: archive-status archive-list archive-cleanup archive-gc

archive-status: ## Check IPFS node status and storage
	$(PYTHON) scripts/archival/manage_archives.py status

archive-list: ## List archived sweeps with CIDs
	$(PYTHON) scripts/archival/manage_archives.py list-sweeps

archive-cleanup: ## Run retention cleanup (unpin old sweeps)
	$(PYTHON) scripts/archival/manage_archives.py cleanup

archive-gc: ## Trigger IPFS garbage collection
	$(PYTHON) scripts/archival/manage_archives.py gc

# ============================================================
# Release
# ============================================================
.PHONY: release-patch release-minor release-major changelog

release-patch: ## Bump patch version (0.1.0 → 0.1.1)
	bash scripts/release/create-release.sh patch

release-minor: ## Bump minor version (0.1.0 → 0.2.0)
	bash scripts/release/create-release.sh minor

release-major: ## Bump major version (0.1.0 → 1.0.0)
	bash scripts/release/create-release.sh major

changelog: ## Generate changelog entries from git commits
	bash scripts/release/generate-changelog.sh

# ============================================================
# Cleanup
# ============================================================
.PHONY: clean clean-all

clean: ## Clean generated files (caches, build artifacts)
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name '*.pyc' -delete 2>/dev/null || true
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov
	rm -rf frontend/dashboard/dist frontend/dashboard/node_modules/.vite
	rm -rf site/ target/
	rm -f test.db coverage.xml coverage-*.xml
	rm -rf test-results/
	@echo "Cleaned"

clean-all: clean ## Clean everything including node_modules and .venv
	rm -rf .venv
	rm -rf frontend/dashboard/node_modules
	@echo "Deep cleaned (run 'make setup' to reinstall)"
