# GitHub Repository Setup

Complete guide for setting up the Orbital SIGINT repository on GitHub,
configuring branch protection, CI/CD, environments, and publishing
the first release.

## Repository Creation

```bash
# Option 1: Create via GitHub CLI
gh repo create orbital-sigint \
    --public \
    --description "Distributed Multi-Source Anomaly Detection & Event Correlation Platform"

# Option 2: Create on github.com, then connect locally
git remote add origin git@github.com:<USERNAME>/orbital-sigint.git

# Push the existing codebase
git branch -M main
git push -u origin main
git push origin develop
```

## Repository Settings

### General (Settings -> General)

| Setting | Value |
|---------|-------|
| **Description** | Distributed Multi-Source Anomaly Detection & Event Correlation Platform |
| **Website** | `https://<USERNAME>.github.io/orbital-sigint` |
| **Topics** | `anomaly-detection`, `sigint`, `osint`, `geospatial`, `raspberry-pi`, `hailo`, `k3s`, `postgresql`, `maplibre`, `distributed-systems`, `event-correlation`, `ml-deployment`, `edge-computing`, `iot`, `intelligence-fusion` |

### Branch Protection (Settings -> Branches)

#### `main` branch

| Rule | Value |
|------|-------|
| Require a pull request before merging | Yes |
| Required approvals | 1 |
| Dismiss stale reviews | Yes |
| Require status checks to pass | Yes |
| **Required checks** | `Python Lint`, `Unit Tests`, `Security Tests` |
| Require conversation resolution | Yes |
| Restrict who can push | Maintainers only |
| Do not allow bypassing | Yes |
| Allow force pushes | No |
| Allow deletions | No |

#### `develop` branch

| Rule | Value |
|------|-------|
| Require status checks to pass | Yes |
| **Required checks** | `Python Lint`, `Unit Tests` |
| Allow direct push | Yes (for maintainers) |

### Environments (Settings -> Environments)

#### `production`

| Setting | Value |
|---------|-------|
| Required reviewers | Add yourself (or your team) |
| Wait timer | 1 minute |
| Deployment branches | `main` only |

This environment is referenced by the `deploy.yml` workflow.  GitHub will
pause for manual approval before deploying to the Pi cluster.

### Pages (Settings -> Pages)

| Setting | Value |
|---------|-------|
| Source | Deploy from a branch |
| Branch | `gh-pages` / `/ (root)` |

MkDocs deploys documentation to the `gh-pages` branch automatically
via `mkdocs gh-deploy` or `make docs-deploy`.

### Actions (Settings -> Actions -> General)

| Setting | Value |
|---------|-------|
| Actions permissions | Allow all actions and reusable workflows |
| Fork pull request workflows | Require approval for first-time contributors |
| Workflow permissions | Read and write permissions |

### Secrets (Settings -> Secrets and variables -> Actions)

No additional secrets are required:

| Secret | Source | Used By |
|--------|--------|---------|
| `GITHUB_TOKEN` | Auto-provided | Container registry auth, PR comments |
| SSH keys | Pre-installed on self-hosted runner | `deploy.yml` (Pi cluster access) |

## Self-Hosted Runner

The ThinkStation needs a GitHub Actions runner for deployment workflows.
See [infra/ci/runner-labels.md](../../infra/ci/runner-labels.md) for details.

```bash
bash infra/ci/setup-runner.sh https://github.com/<USERNAME>/orbital-sigint
```

Verify at: Settings -> Actions -> Runners

## First Push Checklist

Before pushing to GitHub for the first time:

```bash
# 1. Verify .gitignore covers secrets
grep -q "\.env$" .gitignore && echo "OK" || echo "ADD .env to .gitignore"

# 2. Verify no keys in the repo
find . -name "*.key" -not -path "./.git/*" | grep -q . && echo "KEYS FOUND" || echo "OK"

# 3. Verify no hardcoded credentials
bash scripts/setup/security-audit.sh

# 4. Verify CI workflows parse
python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yaml'))" && echo "ci.yaml OK"
python -c "import yaml; yaml.safe_load(open('.github/workflows/integration.yml'))" && echo "integration.yml OK"

# 5. Verify tests pass locally
make test
make test-security

# 6. Push
git push -u origin main
```

## First Release

```bash
# 1. Bump version across all files
bash scripts/release/create-release.sh minor  # 0.0.0 -> 0.1.0

# 2. Generate changelog
bash scripts/release/generate-changelog.sh

# 3. Edit changelog with release notes
$EDITOR CHANGELOG.md

# 4. Commit and tag
git add pyproject.toml infra/helm/orbital-sigint/Chart.yaml \
        services/api/main.py CHANGELOG.md
git commit -m "release: v0.1.0"
git tag v0.1.0
git push origin main --tags

# 5. Create GitHub Release (triggers build-images.yml + deploy.yml)
gh release create v0.1.0 \
    --title "v0.1.0 -- Initial Release" \
    --notes-file CHANGELOG.md
```

## Documentation Deployment

```bash
# First time: build and deploy to GitHub Pages
make docs-deploy
# or: mkdocs gh-deploy --force

# Verify at: https://<USERNAME>.github.io/orbital-sigint
```

Subsequent documentation updates can be deployed with `make docs-deploy`
or automatically via a CI step (add to `ci.yaml` if desired).

## Badges

After the first CI run completes, the status badges in `README.md` will
be live.  Update the `<OWNER>` placeholder:

```bash
# Replace placeholder with your GitHub username
sed -i 's/<OWNER>/YOUR_USERNAME/g' README.md
git add README.md
git commit -m "docs: update badge URLs"
git push
```

Verify at: `https://github.com/<USERNAME>/orbital-sigint/actions`

## Dependabot

Automated dependency updates are configured in `.github/dependabot.yml`.
Dependabot will open PRs weekly (Python, npm) and monthly (Rust, Docker,
GitHub Actions).  PRs are labeled and use conventional commit prefixes.

## Recommended GitHub Apps

| App | Purpose |
|-----|---------|
| [Codecov](https://codecov.io) | Coverage reporting on PRs |
| [Renovate](https://renovatebot.com) | Alternative to Dependabot (more configurable) |
| [Stale](https://github.com/actions/stale) | Auto-close stale issues/PRs |

## Related Documentation

| Document | Content |
|----------|---------|
| [Branching Strategy](branching-strategy.md) | Git workflow, conventional commits, branch protection |
| [CI/CD Guide](ci-cd-guide.md) | Workflow details, job dependency graph, secrets |
| [Deployment Guide](deployment-guide.md) | Pi cluster deployment procedure |
| [Rollback Guide](rollback-guide.md) | Rollback procedures and decision matrix |
| [Operations Runbook](operations-runbook.md) | Daily operations, log viewing, troubleshooting |
