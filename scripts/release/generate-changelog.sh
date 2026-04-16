#!/bin/bash
# =============================================================================
# Generate Changelog — Orbital SIGINT Systems
#
# Generates Keep-a-Changelog-style entries from git commit messages since
# the last tag.  Commits are categorised by conventional-commit prefix:
#
#   feat:     → ### Added
#   fix:      → ### Fixed
#   refactor: → ### Changed
#   perf:     → ### Performance
#   docs:     → ### Documentation
#   test:     → ### Tests
#   chore:    → ### Maintenance
#
# Commits without a recognised prefix are listed under ### Other.
#
# Usage:
#   bash scripts/release/generate-changelog.sh             # since last tag
#   bash scripts/release/generate-changelog.sh v0.1.0      # since specific tag
#   bash scripts/release/generate-changelog.sh >> CHANGELOG.md  # append
# =============================================================================
set -euo pipefail

SINCE_TAG="${1:-}"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

# Determine range
if [ -n "$SINCE_TAG" ]; then
    LAST_TAG="$SINCE_TAG"
elif git describe --tags --abbrev=0 > /dev/null 2>&1; then
    LAST_TAG=$(git describe --tags --abbrev=0)
else
    LAST_TAG=""
fi

if [ -n "$LAST_TAG" ]; then
    RANGE="${LAST_TAG}..HEAD"
    echo "# Changes since ${LAST_TAG}"
else
    RANGE="HEAD"
    echo "# All changes (no previous tags)"
fi

COMMIT_COUNT=$(git log ${RANGE} --oneline 2>/dev/null | wc -l)
echo "# (${COMMIT_COUNT} commits)"
echo ""

# Helper: extract commits matching a pattern, strip the prefix
extract() {
    local pattern="$1"
    local label="$2"

    local entries
    entries=$(git log ${RANGE} --oneline --format="%s" 2>/dev/null \
        | grep -iE "^${pattern}" \
        | sed -E "s/^${pattern}(\([^)]*\))?: ?//" \
        | sed 's/^/- /' \
        || true)

    if [ -n "$entries" ]; then
        echo "### ${label}"
        echo "$entries"
        echo ""
    fi
}

extract "feat"     "Added"
extract "fix"      "Fixed"
extract "refactor" "Changed"
extract "perf"     "Performance"
extract "docs"     "Documentation"
extract "test"     "Tests"
extract "chore"    "Maintenance"
extract "ci"       "CI/CD"
extract "build"    "Build"
extract "release"  "Release"

# Catch-all for commits that don't match any prefix
OTHER=$(git log ${RANGE} --oneline --format="%s" 2>/dev/null \
    | grep -ivE "^(feat|fix|refactor|perf|docs|test|chore|ci|build|release)" \
    | sed 's/^/- /' \
    || true)

if [ -n "$OTHER" ]; then
    echo "### Other"
    echo "$OTHER"
    echo ""
fi
