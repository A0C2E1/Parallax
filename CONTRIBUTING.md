# Contributing to Orbital SIGINT Systems

Thank you for your interest in contributing. This document covers development setup, code style, architecture conventions, and the process for adding new data sources or rules.

## Development Setup

1. Fork and clone the repository
2. Follow the Quick Start in [README.md](README.md)
3. Create a feature branch: `git checkout -b feature/your-feature`
4. Make changes with tests
5. Run the test suite: `make test`
6. Run linting: `make lint`
7. Submit a pull request

## Code Style

### Python

- Format with **Black** (line length 100)
- Lint with **Ruff**
- Type hints on all function signatures
- Docstrings on all public functions (Google style)
- Tests for all new functionality
- `from __future__ import annotations` at the top of every module

### Rust

- Format with **rustfmt**
- Lint with **clippy** (`cargo clippy -- -D warnings`)
- Documentation comments on public items

### JavaScript / React

- ESLint with project config
- Functional components with hooks (no class components)
- CSS variables for all colors — never hardcode hex values, use `var(--accent-cyan)` etc.
- CSS Modules per component (no Tailwind, no inline styles)
- Zustand for global state, `useState` for local UI state

## Architecture Principles

- **Layer isolation:** Each layer communicates through defined interfaces (Pydantic schemas, not raw dicts).
- **Source-agnostic schema:** New data sources should only need a new source module + enum value. The Observation schema is universal.
- **Explainability first:** Every Candidate Event must have a human-readable `explanation_summary` and structured `explanation_detail`.
- **Graceful degradation:** If a source or service fails, the rest continues. Never crash the sweep.
- **Rust at edges, Python in the middle:** Hot-path binary parsing in Rust, analytics and API in Python.
- **No over-engineering:** Don't add features, abstractions, or configuration for hypothetical future needs. Keep solutions simple and focused.

## Adding a New Data Source

1. Create `services/sources/your_source.py` extending `BaseSource`
   - Implement `fetch()` → `list[ObservationCreate]`
   - Implement `health_check()` → `bool`
   - Handle all errors internally — never crash the sweep
2. Add `source_type` value to `SourceType` enum in `services/shared/schemas.py`
3. Add the enum value to `services/db/models.py` SourceTypeEnum
4. Create an Alembic migration if needed: `alembic revision --autogenerate -m "add your_source type"`
5. Register in `services/sources/runner.py` `_build_sources()` with env var gating
6. Add env vars to `.env.example`
7. Add tests in `tests/unit/test_your_source.py`
8. Add a layer toggle in `frontend/dashboard/src/store/index.js` layers object
9. Add toggle UI in `frontend/dashboard/src/components/Sidebar/LayerPanel.jsx`
10. Update the Data Sources table in `README.md`

## Adding a New Rule

1. Create rule class in `services/rules_engine/rules/` extending `BaseRule`
   - Implement `evaluate(ctx: RuleContext) → list[RuleMatch]`
   - Set `rule_id`, `rule_name`, `severity`, `priority`
2. Register in `services/rules_engine/pipeline.py` `__init__` method
3. Add tests in `tests/unit/test_your_rule.py`
4. The rule appears automatically in the dashboard rules panel — no frontend changes needed

## Adding a Dashboard Component

1. Create directory: `frontend/dashboard/src/components/YourComponent/`
2. Create `YourComponent.jsx` + `yourcomponent.css`
3. Use project CSS variables from `index.css` (never hardcode colors)
4. Follow existing patterns: `CSIStatusPanel.jsx` for sidebar panels, `CSIHeatmap.jsx` for map layers
5. Add API functions in `frontend/dashboard/src/api/` if new endpoints are needed
6. Add Zustand state slice in `store/index.js` if needed

## Running Tests

```bash
# All tests
make test

# Unit tests only
pytest tests/unit/ -v

# Specific test file
pytest tests/unit/test_sigmf.py -v

# SDR tests
pytest tests/unit/test_sigmf.py tests/unit/test_rf_features.py tests/unit/test_hackrf_source.py tests/unit/test_kraken_source.py tests/unit/test_sdr_orchestrator.py -v

# Integration tests (requires running database + Redis)
pytest tests/integration/ -v -m integration

# Rust tests
cargo test --manifest-path services/ingestion/Cargo.toml

# Frontend linting
cd frontend/dashboard && npm run lint
```

## Commit Messages

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
feat: add NOAA earthquake source module
fix: handle empty GDELT response gracefully
docs: add deployment guide for Pi cluster
test: add cross-domain correlation rule tests
refactor: extract geo utilities to shared module
chore: update Python dependencies
```

## Pull Request Process

1. Ensure all tests pass (`make test`)
2. Ensure linting passes (`make lint`)
3. Update documentation if adding new features
4. Add a changelog entry under `[Unreleased]` in `CHANGELOG.md`
5. Request review from a maintainer
6. Squash merge into main

## Questions?

Open an issue on GitHub for questions about architecture, data sources, or deployment.
