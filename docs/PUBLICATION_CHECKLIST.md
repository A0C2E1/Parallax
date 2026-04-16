# Publication Checklist

Comprehensive checklist for preparing the Orbital SIGINT Systems repository for GitHub publication.

---

## Automated Verification

Run the automated check first:

```bash
bash scripts/setup/verify-publication.sh
```

This validates 90+ checks across structure, code, infrastructure, documentation, tests, security, and completeness.

---

## Before Publishing to GitHub

### Code Quality

- [ ] All unit tests pass: `make test`
- [ ] SDR tests pass: `pytest tests/unit/test_sigmf.py tests/unit/test_rf_features.py tests/unit/test_hackrf_source.py tests/unit/test_kraken_source.py tests/unit/test_sdr_orchestrator.py tests/unit/test_iq_replay.py -v`
- [ ] Lint clean: `make lint`
- [ ] No syntax errors in any Python file
- [ ] Rust firmware compiles: `cargo check --manifest-path services/ingestion/Cargo.toml`
- [ ] Frontend builds: `cd frontend/dashboard && npm run build`

### Security

- [ ] No `.env` file committed (only `.env.example`)
- [ ] No private keys in repository (`infra/wireguard/keys/*.key` is gitignored)
- [ ] No hardcoded API keys or passwords in source code
- [ ] `values-secrets.yaml` is gitignored (only `.example` committed)
- [ ] Database credentials use environment variables exclusively
- [ ] Review `.gitignore` covers all sensitive/generated files

### Documentation

- [ ] README.md is comprehensive and accurate
- [ ] LICENSE file present (MIT)
- [ ] CONTRIBUTING.md with development setup and guidelines
- [ ] CHANGELOG.md with v0.1.0 entries
- [ ] Architecture documentation current (system-overview, network-diagram)
- [ ] API reference matches actual endpoints (50+)
- [ ] Data dictionary matches actual database schema
- [ ] All 15 source types documented in source-types.md
- [ ] Rules engine: all 10 rules documented
- [ ] Anomaly detection: all 3 models documented
- [ ] CSI intelligence: all 3 tiers documented
- [ ] Correlation engine: all 3 stages documented
- [ ] Evaluation framework documented
- [ ] At least one case study report generated
- [ ] Operations runbook reviewed
- [ ] Deployment guide tested end-to-end
- [ ] Mermaid diagrams render correctly on GitHub

### Screenshots

- [ ] Dashboard overview screenshot captured
- [ ] Evidence panel screenshot captured
- [ ] Timeline replay screenshot captured
- [ ] Node health panel screenshot captured
- [ ] Architecture diagram overlay screenshot captured
- [ ] Evaluation metrics screenshot captured
- [ ] Screenshots added to README.md (replacing placeholders)
- [ ] Portfolio one-pager updated with real metrics

### Demo Video (Optional but Recommended)

- [ ] Database populated with ACLED + GDELT + FIRMS data
- [ ] ISS geometry computed for historical events
- [ ] At least 10 sweep cycles completed
- [ ] Anomaly models trained and deployed
- [ ] Evaluation metrics generated
- [ ] Video recorded following `docs/demo/demo-video-script.md`
- [ ] Video hosted (YouTube/Vimeo) and linked in README

### Infrastructure

- [ ] Docker compose starts cleanly: `docker compose -f infra/docker/docker-compose.dev.yaml up -d`
- [ ] Alembic migrations apply cleanly: `alembic upgrade head`
- [ ] Helm chart lint passes: `helm lint infra/helm/orbital-sigint/`
- [ ] All Dockerfiles build: `bash infra/docker/build-all.sh` (or individual builds)
- [ ] All shell scripts are executable and have correct shebangs

---

## GitHub Repository Settings

### Repository Configuration

- [ ] **Description:** "Distributed Multi-Source Anomaly Detection & Event Correlation Platform"
- [ ] **Topics:** `anomaly-detection`, `sigint`, `osint`, `geospatial`, `raspberry-pi`, `hailo`, `k3s`, `postgresql`, `maplibre`, `distributed-systems`, `event-correlation`, `ml-deployment`, `fastapi`, `react`, `rust`
- [ ] **Website:** Link to GitHub Pages documentation site
- [ ] **Default branch:** `main`

### Branch Protection (main)

- [ ] Require pull request reviews before merging
- [ ] Require status checks to pass (CI)
- [ ] Require branches to be up to date

### GitHub Pages

- [ ] Enable GitHub Pages from `gh-pages` branch
- [ ] Deploy docs: `make docs-deploy`
- [ ] Verify site loads at `https://<user>.github.io/orbital-sigint/`

### GitHub Actions (Optional)

- [ ] CI workflow: lint + test on push
- [ ] Documentation deployment on merge to main
- [ ] Docker image builds on release tags

---

## Post-Publication

### Immediate

- [ ] Verify CI runs on first push
- [ ] Verify GitHub Pages documentation site deploys
- [ ] Verify README renders correctly with Mermaid diagram
- [ ] Verify all relative links work in documentation
- [ ] Test `git clone` + Quick Start instructions from README

### Portfolio Integration

- [ ] Add repository to resume/CV
- [ ] Add to personal website portfolio section
- [ ] Update LinkedIn with project summary
- [ ] Write blog post or project summary (optional)
- [ ] Submit to relevant conferences/showcases (optional)

### Ongoing Maintenance

- [ ] Monitor GitHub Issues for questions
- [ ] Keep dependencies updated (Dependabot)
- [ ] Add evaluation results as data accumulates
- [ ] Document any hardware acquisitions (HackRF, KrakenSDR)
