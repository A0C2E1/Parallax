#!/bin/bash
# =============================================================================
# Orbital SIGINT — Build all production Docker images (multi-arch)
#
# Builds for ARM64 (Raspberry Pi 5) and AMD64 (ThinkStation P520).
# Uses Docker Buildx for cross-platform builds.
#
# Usage:
#   ./build-all.sh                           # Build + push all, default tag
#   TAG=v0.2.0 ./build-all.sh               # Custom tag
#   PLATFORMS=linux/arm64 ./build-all.sh     # ARM64 only
#   PUSH=false ./build-all.sh               # Local build only (native arch)
# =============================================================================
set -euo pipefail

REGISTRY="${REGISTRY:-ghcr.io/orbital-sigint}"
TAG="${TAG:-latest}"
PLATFORMS="${PLATFORMS:-linux/arm64,linux/amd64}"
PUSH="${PUSH:-true}"

echo "=== Building Orbital SIGINT Docker Images ==="
echo "Registry:  $REGISTRY"
echo "Tag:       $TAG"
echo "Platforms: $PLATFORMS"
echo "Push:      $PUSH"
echo ""

# Navigate to project root (two levels up from infra/docker/)
cd "$(dirname "$0")/../.."

# Ensure buildx builder exists
if ! docker buildx inspect orbital-builder &>/dev/null; then
    echo "Creating buildx builder: orbital-builder"
    docker buildx create --name orbital-builder --driver docker-container --use
else
    docker buildx use orbital-builder
fi

# Build flags
BUILD_FLAGS="--platform $PLATFORMS"
if [ "$PUSH" = "true" ]; then
    BUILD_FLAGS="$BUILD_FLAGS --push"
else
    # --load only works for single platform
    BUILD_FLAGS="--load"
    echo "NOTE: --load mode uses native platform only (no cross-build)"
fi

# --- Python services (build from project root) ---
for service in api sources inference; do
    echo ""
    echo "--- Building $service ---"
    docker buildx build \
        $BUILD_FLAGS \
        -f "infra/docker/Dockerfile.${service}.prod" \
        -t "${REGISTRY}/${service}:${TAG}" \
        .
    echo "    ✓ ${REGISTRY}/${service}:${TAG}"
done

# --- Frontend (build from project root) ---
echo ""
echo "--- Building frontend ---"
docker buildx build \
    $BUILD_FLAGS \
    -f "infra/docker/Dockerfile.frontend.prod" \
    -t "${REGISTRY}/frontend:${TAG}" \
    .
echo "    ✓ ${REGISTRY}/frontend:${TAG}"

# --- Ingestion (Rust — build context is services/ingestion/) ---
if [ -f "services/ingestion/Cargo.toml" ]; then
    echo ""
    echo "--- Building ingestion (Rust) ---"
    docker buildx build \
        $BUILD_FLAGS \
        -f "infra/docker/Dockerfile.ingestion.prod" \
        -t "${REGISTRY}/ingestion:${TAG}" \
        .
    echo "    ✓ ${REGISTRY}/ingestion:${TAG}"
else
    echo ""
    echo "--- Skipping ingestion (no Cargo.toml found) ---"
fi

echo ""
echo "=== All images built ==="

if [ "$PUSH" = "true" ]; then
    echo ""
    echo "Image manifests:"
    for service in api sources inference frontend ingestion; do
        echo "  ${REGISTRY}/${service}:${TAG}"
    done
fi
