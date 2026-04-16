#!/bin/bash
# =============================================================================
# Create Release — Orbital SIGINT Systems
#
# Bumps the version across all version-bearing files, updates the changelog,
# and prints the git commands to tag and push the release.
#
# Files updated:
#   - pyproject.toml        (project version)
#   - Chart.yaml            (Helm chart version + appVersion)
#   - CHANGELOG.md          (new version section header with date)
#   - services/api/main.py  (FastAPI version string)
#
# Usage:
#   bash scripts/release/create-release.sh patch    # 0.1.0 → 0.1.1
#   bash scripts/release/create-release.sh minor    # 0.1.0 → 0.2.0
#   bash scripts/release/create-release.sh major    # 0.1.0 → 1.0.0
#   bash scripts/release/create-release.sh 0.3.0    # explicit version
# =============================================================================
set -euo pipefail

BUMP_TYPE="${1:-patch}"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

echo "============================================================"
echo "  Orbital SIGINT — Create Release"
echo "============================================================"
echo ""

# ---------------------------------------------------------------------------
# Read current version from pyproject.toml
# ---------------------------------------------------------------------------

CURRENT=$(grep '^version = ' pyproject.toml | head -1 | sed 's/version = "\(.*\)"/\1/')
if [ -z "$CURRENT" ]; then
    echo "ERROR: Could not read version from pyproject.toml"
    exit 1
fi
echo "Current version: ${CURRENT}"

# ---------------------------------------------------------------------------
# Compute new version
# ---------------------------------------------------------------------------

IFS='.' read -r MAJOR MINOR PATCH <<< "$CURRENT"

case "$BUMP_TYPE" in
    major)
        MAJOR=$((MAJOR + 1)); MINOR=0; PATCH=0
        ;;
    minor)
        MINOR=$((MINOR + 1)); PATCH=0
        ;;
    patch)
        PATCH=$((PATCH + 1))
        ;;
    [0-9]*)
        # Explicit version string (e.g., 0.3.0)
        IFS='.' read -r MAJOR MINOR PATCH <<< "$BUMP_TYPE"
        ;;
    *)
        echo "Usage: $0 [major|minor|patch|X.Y.Z]"
        exit 1
        ;;
esac

NEW_VERSION="${MAJOR}.${MINOR}.${PATCH}"
echo "New version:     ${NEW_VERSION}"
echo ""

# ---------------------------------------------------------------------------
# Check for uncommitted changes
# ---------------------------------------------------------------------------

if ! git diff --quiet 2>/dev/null; then
    echo "WARNING: You have uncommitted changes."
    echo "  Consider committing or stashing before creating a release."
    echo ""
fi

# ---------------------------------------------------------------------------
# Confirm
# ---------------------------------------------------------------------------

echo -n "Proceed with version bump? (y/N) "
read -r CONFIRM
if [ "${CONFIRM}" != "y" ] && [ "${CONFIRM}" != "Y" ]; then
    echo "Aborted."
    exit 0
fi
echo ""

# ---------------------------------------------------------------------------
# Update pyproject.toml
# ---------------------------------------------------------------------------

sed -i "s/^version = \".*\"/version = \"${NEW_VERSION}\"/" pyproject.toml
echo "  [updated] pyproject.toml → version = \"${NEW_VERSION}\""

# ---------------------------------------------------------------------------
# Update Helm Chart.yaml
# ---------------------------------------------------------------------------

CHART_FILE="infra/helm/orbital-sigint/Chart.yaml"
if [ -f "$CHART_FILE" ]; then
    sed -i "s/^version: .*/version: ${NEW_VERSION}/" "$CHART_FILE"
    sed -i "s/^appVersion: .*/appVersion: \"${NEW_VERSION}\"/" "$CHART_FILE"
    echo "  [updated] Chart.yaml → version: ${NEW_VERSION}, appVersion: \"${NEW_VERSION}\""
fi

# ---------------------------------------------------------------------------
# Update FastAPI version in main.py
# ---------------------------------------------------------------------------

MAIN_PY="services/api/main.py"
if [ -f "$MAIN_PY" ]; then
    sed -i "s/version=\"[0-9]*\.[0-9]*\.[0-9]*\"/version=\"${NEW_VERSION}\"/" "$MAIN_PY"
    echo "  [updated] main.py → version=\"${NEW_VERSION}\""
fi

# ---------------------------------------------------------------------------
# Update CHANGELOG.md
# ---------------------------------------------------------------------------

DATE=$(date +%Y-%m-%d)
if [ -f "CHANGELOG.md" ]; then
    sed -i "s/## \[Unreleased\]/## [Unreleased]\n\n## [${NEW_VERSION}] - ${DATE}/" CHANGELOG.md
    echo "  [updated] CHANGELOG.md → [${NEW_VERSION}] - ${DATE}"
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

echo ""
echo "============================================================"
echo "  Version bumped: ${CURRENT} → ${NEW_VERSION}"
echo "============================================================"
echo ""
echo "Next steps:"
echo ""
echo "  1. Review and edit CHANGELOG.md with release notes:"
echo "     \$EDITOR CHANGELOG.md"
echo ""
echo "  2. Generate changelog entries from commits:"
echo "     bash scripts/release/generate-changelog.sh"
echo ""
echo "  3. Commit the version bump:"
echo "     git add pyproject.toml infra/helm/orbital-sigint/Chart.yaml CHANGELOG.md services/api/main.py"
echo "     git commit -m 'release: v${NEW_VERSION}'"
echo ""
echo "  4. Tag and push:"
echo "     git tag v${NEW_VERSION}"
echo "     git push origin main --tags"
echo ""
echo "  5. Create GitHub release from the tag (triggers Docker build + deploy):"
echo "     gh release create v${NEW_VERSION} --title 'v${NEW_VERSION}' --notes-file CHANGELOG.md"
