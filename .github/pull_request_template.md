## Description

<!-- What does this PR do? Why is it needed? Link to related issues if any. -->


## Type of Change

- [ ] Feature (new functionality)
- [ ] Bug fix (corrects an issue)
- [ ] Refactor (no functional change)
- [ ] Documentation
- [ ] Infrastructure / CI
- [ ] Tests
- [ ] Release

## Layer(s) Affected

<!-- Check all that apply. See docs/architecture/system-overview.md -->

- [ ] Layer A: Ingestion (sources, sweep runner, SDR)
- [ ] Layer B: Normalization (feature extraction, schemas)
- [ ] Layer C: Event Store (database, repository, migrations)
- [ ] Layer D: Inference (rules engine, ML scoring, correlation)
- [ ] Layer E: Interface (API, dashboard, WebSocket)
- [ ] Layer F: Orchestration (deployment, CI/CD, monitoring)

## Testing

- [ ] Unit tests added/updated
- [ ] Integration tests added/updated (if applicable)
- [ ] Security tests added/updated (if auth/validation related)
- [ ] Manually tested on local dev environment
- [ ] Tested on Pi cluster (if deployment-related)

## Checklist

- [ ] Code follows project conventions (see `pyproject.toml` ruff config)
- [ ] No secrets, API keys, or passwords in code
- [ ] Pydantic schemas updated if data model changed
- [ ] Database migration added if schema changed
- [ ] Dashboard components updated if new data exposed via API
- [ ] Input validation/sanitisation covers new fields
- [ ] Auth role requirements set for new endpoints
- [ ] Documentation updated
- [ ] CHANGELOG.md updated under `[Unreleased]` (for user-facing changes)
- [ ] Conventional commit messages used (`feat:`, `fix:`, `refactor:`, etc.)
