# Branching Strategy

Git branching model and pull request workflow for the Orbital SIGINT project.

## Branches

| Branch | Purpose | Protection | CI Triggers |
|--------|---------|------------|-------------|
| `main` | Production-ready code — every commit is deployable | Require PR, CI pass, 1 review | `ci.yaml`, `integration.yml` |
| `develop` | Integration branch for the next release | Require CI pass | `ci.yaml` |
| `feature/*` | New features (branch from `develop`) | None | `ci.yaml` on PR |
| `fix/*` | Bug fixes (branch from `develop` or `main`) | None | `ci.yaml` on PR |
| `release/v*` | Release preparation (branch from `develop`) | None | `ci.yaml`, `integration.yml` on PR |

## Workflow

### Feature Development

```
develop ──────┬─────────────────────── develop
              │                           ↑
              └── feature/chain-viz ──────┘
                  (work, commit, push)   (PR, review, CI, merge)
```

```bash
# 1. Branch from develop
git checkout develop && git pull
git checkout -b feature/my-feature

# 2. Develop with conventional commits
git commit -m "feat: add chain timeline component"
git commit -m "test: add chain detector unit tests"
git commit -m "docs: update correlation section in README"

# 3. Push and create PR to develop
git push -u origin feature/my-feature
gh pr create --base develop --title "feat: chain timeline visualization"

# 4. CI runs automatically (lint, unit tests, security scan)
# 5. Request review, address feedback
# 6. Squash-merge to develop
```

### Release

```
develop ──────────────────────── develop ← (merge main back)
              │                     ↑
              └── release/v0.2.0 ───┘──→ main ──→ tag v0.2.0
                  (version bump)    (PR)  (merge)  (triggers build + deploy)
```

```bash
# 1. Branch from develop
git checkout develop && git pull
git checkout -b release/v0.2.0

# 2. Bump version across all files
bash scripts/release/create-release.sh minor

# 3. Generate and edit changelog
bash scripts/release/generate-changelog.sh
$EDITOR CHANGELOG.md

# 4. Commit and push
git add -A
git commit -m "release: v0.2.0"
git push -u origin release/v0.2.0

# 5. Create PR to main — CI + integration tests must pass
gh pr create --base main --title "release: v0.2.0"

# 6. After merge to main: tag and release
git checkout main && git pull
git tag v0.2.0
git push origin v0.2.0

# 7. Create GitHub Release (triggers build-images.yml + deploy.yml)
gh release create v0.2.0 --title "v0.2.0" --notes-file CHANGELOG.md

# 8. Merge main back to develop
git checkout develop
git merge main
git push origin develop
```

### Hotfix

```
main ──────────────────── main
         │                  ↑
         └── fix/critical ──┘──→ (also merge to develop)
```

```bash
# 1. Branch from main (not develop — hotfixes are urgent)
git checkout main && git pull
git checkout -b fix/critical-auth-bypass

# 2. Fix, test, commit
git commit -m "fix: reject expired API keys in cache path"

# 3. PR to main
gh pr create --base main --title "fix: critical auth bypass"

# 4. After merge: also merge to develop
git checkout develop
git merge main
git push origin develop
```

## Conventional Commits

All commits should follow the [Conventional Commits](https://www.conventionalcommits.org/)
specification. The changelog generator (`scripts/release/generate-changelog.sh`)
categorises commits by prefix:

| Prefix | Category | Example |
|--------|----------|---------|
| `feat:` | Added | `feat: add IPFS archival to sweep runner` |
| `fix:` | Fixed | `fix: correct latitude validation range` |
| `refactor:` | Changed | `refactor: extract auth middleware from main.py` |
| `perf:` | Performance | `perf: add covering index for observation queries` |
| `docs:` | Documentation | `docs: add rollback guide` |
| `test:` | Tests | `test: add security test suite` |
| `chore:` | Maintenance | `chore: update hdbscan to 0.8.42` |
| `ci:` | CI/CD | `ci: add integration test workflow` |

Scope is optional: `feat(correlation): add recurrence detection`

## Branch Protection Rules

Configure these in GitHub → Settings → Branches → Branch protection rules.

### `main`

| Setting | Value |
|---------|-------|
| Require pull request before merging | Yes |
| Required approvals | 1 |
| Dismiss stale reviews | Yes |
| Require status checks to pass | Yes |
| Required checks | `Python Lint`, `Unit Tests`, `Security Tests`, `Integration Tests` |
| Require conversation resolution | Yes |
| Restrict who can push | Maintainers only |
| Allow force pushes | No |
| Allow deletions | No |

### `develop`

| Setting | Value |
|---------|-------|
| Require status checks to pass | Yes |
| Required checks | `Python Lint`, `Unit Tests` |
| Allow direct push | Yes (for maintainers) |
| Allow force pushes | No |

## CI Pipeline per Branch

| Event | `ci.yaml` | `integration.yml` | `build-images.yml` | `deploy.yml` |
|-------|-----------|-------------------|-------------------|-------------|
| Push to `main` | Yes | Yes | — | — |
| Push to `develop` | Yes | — | — | — |
| PR to `main` | Yes | Yes | — | — |
| PR to `develop` | Yes | — | — | — |
| Tag `v*` | — | — | Yes | — |
| Release published | — | — | — | Yes (auto-deploy) |
| Manual dispatch | — | — | Yes | Yes |
