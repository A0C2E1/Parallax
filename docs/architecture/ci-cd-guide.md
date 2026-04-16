# CI/CD Pipeline Guide

## Overview

The CI/CD pipeline automates linting, testing, building, and deployment
across the full Orbital SIGINT stack (Python, React, Rust).

```
Push/PR → Lint → Unit Test → Security Test
                                   ↓
Integration Test (PostGIS + Redis) → Security Scan
                                          ↓
Tag v* → Build Docker Images (5 services, multi-arch)
                                          ↓
Release → Deploy to Pi Cluster → Health Check → Smoke Test
                                      ↓ (fail)
                                 Auto-Rollback
```

## Workflows

### 1. CI — Lint & Test

**File:** `.github/workflows/ci.yaml`

Runs on every push and PR. Fast feedback on code quality.

| Job | Runner | Purpose |
|-----|--------|---------|
| `lint-python` | ubuntu-latest | Ruff lint + format check, mypy (non-blocking) |
| `lint-frontend` | ubuntu-latest | ESLint + Vite build check |
| `lint-rust` | ubuntu-latest | cargo check + clippy + rustfmt |
| `test-unit` | ubuntu-latest | pytest `tests/unit/` with coverage |
| `test-security` | ubuntu-latest | pytest `tests/security/` (59 tests) |
| `test-integration` | ubuntu-latest | pytest `tests/integration/` with PostGIS + Redis |
| `test-rust` | ubuntu-latest | cargo test |
| `security-scan` | ubuntu-latest | pip-audit, secret scan, private key check |

**Triggers:** Push to `main`/`develop`, PR to `main`

### 2. Integration Tests

**File:** `.github/workflows/integration.yml`

Dedicated workflow with real database services for thorough testing.

| Step | Description |
|------|-------------|
| PostgreSQL + Redis | Service containers with health checks |
| Alembic migrations | Full schema setup from scratch |
| Integration tests | API endpoint tests with real DB |
| Security tests | Auth enforcement with `AUTH_REQUIRED=true` |
| Performance tests | Index verification, response time (non-blocking) |
| API smoke test | Start uvicorn, curl 5 endpoints |

**Triggers:** Push to `main`, PR to `main`

### 3. Build Docker Images

**File:** `.github/workflows/build-images.yml`

Builds 5 multi-architecture Docker images and pushes to GHCR.

| Image | Dockerfile | Platforms |
|-------|-----------|-----------|
| `api` | `Dockerfile.api.prod` | linux/amd64, linux/arm64 |
| `sources` | `Dockerfile.sources.prod` | linux/amd64, linux/arm64 |
| `inference` | `Dockerfile.inference.prod` | linux/amd64, linux/arm64 |
| `frontend` | `Dockerfile.frontend.prod` | linux/amd64, linux/arm64 |
| `ingestion` | `Dockerfile.ingestion.prod` | linux/amd64, linux/arm64 |

**Triggers:** Push tag `v*`, manual dispatch

### 4. Deploy to Pi Cluster

**File:** `.github/workflows/deploy.yml`

Deploys to the 5-node Pi cluster via Helm from the self-hosted runner.

| Phase | Steps |
|-------|-------|
| Pre-check | SSH verification, K3s node check, Helm lint, diff preview |
| Deploy | Helm upgrade with production values, rollout wait |
| Verify | Health check (2 min retry), auto-rollback on failure |
| Post-deploy | Smoke test, cleanup |

**Triggers:** GitHub Release published, manual dispatch

**Safety:** Auto-rollback if `/health` fails after deploy.

## Job Dependency Graph

```
ci.yaml:
  lint-python ──┬── test-unit
                ├── test-security
                └── test-integration [postgres, redis]

  lint-frontend (parallel)

  lint-rust ──── test-rust

  security-scan (parallel)

integration.yml:
  integration-tests [postgres, redis]
    → integration → security → performance → smoke test

build-images.yml:
  build-and-push (5x matrix) → build-summary

deploy.yml:
  pre-check → deploy → summary
```

## Required Secrets

| Secret | Purpose | Configuration |
|--------|---------|---------------|
| `GITHUB_TOKEN` | GHCR authentication, PR comments | Auto-provided by GitHub |
| SSH keys | Pi cluster access | Pre-configured on self-hosted runner |

No external secrets are needed — the self-hosted runner on the ThinkStation
has SSH keys pre-installed for all Pi nodes.

## Environment Protection

Production deployments can require manual approval:

1. Go to **Settings → Environments → production**
2. Enable **Required reviewers**
3. Add team members who can approve deployments

The `deploy.yml` workflow references the `production` environment, so
GitHub will pause for approval before the deploy job runs.

## Monitoring

| What | Where |
|------|-------|
| CI status | README badges, GitHub Actions tab |
| Deployment result | GitHub Actions run summary (pod status, Helm history) |
| Smoke test output | Workflow logs |
| Helm revision history | `ssh pi@10.0.20.3 "helm history orbital -n orbital-sigint"` |
| Live API health | `curl http://10.0.20.5:30768/health` |

## Dependabot

Automated dependency updates are configured in `.github/dependabot.yml`:

| Ecosystem | Directory | Schedule | Limit |
|-----------|-----------|----------|-------|
| pip (Python) | `/` | Weekly | 5 PRs |
| npm (JavaScript) | `/frontend/dashboard` | Weekly | 5 PRs |
| cargo (Rust) | `/services/ingestion` | Monthly | 3 PRs |
| docker | `/infra/docker` | Monthly | — |
| github-actions | `/` | Monthly | — |

## Local CI Shortcuts

```bash
# Run what CI runs, locally
make lint         # Python lint
make test         # Unit tests
make test-security # Security tests
make security-audit # Full audit script
```
