#!/bin/bash
# =============================================================================
# Deploy Orbital SIGINT Systems to the Pi Cluster
#
# Full production deployment from the ThinkStation (10.0.30.3):
#   1. Pre-flight checks (K3s, NFS, Helm)
#   2. Build Docker images (multi-arch ARM64)
#   3. Transfer images to cluster nodes
#   4. Sync ML models to NFS
#   5. Deploy via Helm
#   6. Wait for rollout
#   7. Seed initial data
#   8. Verify everything
#
# Prerequisites:
#   - SSH key access to all Pi nodes
#   - Docker with buildx (for ARM64 cross-compilation)
#   - Helm 3 installed on nexus-master
#   - K3s cluster running (run bootstrap-all.sh first)
#   - NFS exports configured (run setup-nfs-server.sh first)
#
# Usage:
#   ./scripts/setup/deploy-production.sh
#   ./scripts/setup/deploy-production.sh values-prod.yaml values-secrets.yaml
#   SSH_USER=admin SKIP_BUILD=1 ./scripts/setup/deploy-production.sh
# =============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SSH_USER="${SSH_USER:-pi}"
MASTER_IP="10.0.20.3"
ADMIN_IP="10.0.20.5"
AI_IP="10.0.20.4"
STORAGE_IP="10.0.20.11"

# Configuration
HELM_RELEASE="orbital"
NAMESPACE="orbital-sigint"
VALUES_FILE="${1:-infra/helm/orbital-sigint/values.yaml}"
SECRETS_FILE="${2:-}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
SKIP_BUILD="${SKIP_BUILD:-0}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }
step()  { echo -e "\n${CYAN}============================================================${NC}"; echo -e "${CYAN} $*${NC}"; echo -e "${CYAN}============================================================${NC}"; }

cd "$REPO_ROOT"

echo ""
echo "  ╔═══════════════════════════════════════════════════════╗"
echo "  ║     Orbital SIGINT — Production Deployment            ║"
echo "  ╚═══════════════════════════════════════════════════════╝"
echo ""
info "Helm release: $HELM_RELEASE"
info "Namespace:    $NAMESPACE"
info "Values:       $VALUES_FILE"
info "Image tag:    $IMAGE_TAG"
echo ""

# =====================================================================
# [1/8] Pre-flight checks
# =====================================================================
step "[1/8] Pre-flight checks"

# K3s cluster
echo -n "  K3s cluster... "
if ssh "${SSH_USER}@${MASTER_IP}" "kubectl get nodes" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
    ssh "${SSH_USER}@${MASTER_IP}" "kubectl get nodes --no-headers" | while read -r line; do
        echo "    $line"
    done
else
    echo -e "${RED}FAILED${NC}"
    error "Cannot reach K3s on nexus-master ($MASTER_IP)"
    exit 1
fi

# NFS
echo -n "  NFS exports... "
if ssh "${SSH_USER}@${STORAGE_IP}" "showmount -e localhost" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
else
    echo -e "${RED}FAILED${NC}"
    error "NFS not running on nexus-storage ($STORAGE_IP)"
    exit 1
fi

# Helm
echo -n "  Helm on master... "
if ssh "${SSH_USER}@${MASTER_IP}" "helm version --short" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
else
    echo -e "${YELLOW}MISSING${NC} — installing Helm..."
    ssh "${SSH_USER}@${MASTER_IP}" "curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash"
fi

# Docker buildx
if [ "$SKIP_BUILD" != "1" ]; then
    echo -n "  Docker buildx... "
    if docker buildx version &>/dev/null; then
        echo -e "${GREEN}OK${NC}"
    else
        echo -e "${RED}FAILED${NC}"
        error "Docker buildx required for ARM64 image builds"
        exit 1
    fi
fi

# =====================================================================
# [2/8] Build Docker images
# =====================================================================
step "[2/8] Building Docker images"

if [ "$SKIP_BUILD" = "1" ]; then
    info "Skipping build (SKIP_BUILD=1)"
else
    # Build for ARM64 (Pi 5 target) and save as tarballs
    PLATFORM="linux/arm64"
    TMP_IMAGES="/tmp/orbital-images"
    mkdir -p "$TMP_IMAGES"

    for service in api sources inference frontend; do
        info "Building $service for $PLATFORM..."
        docker buildx build \
            --platform "$PLATFORM" \
            -f "infra/docker/Dockerfile.${service}.prod" \
            -t "orbital-sigint/${service}:${IMAGE_TAG}" \
            --output "type=docker,dest=${TMP_IMAGES}/${service}.tar" \
            .
        gzip -f "${TMP_IMAGES}/${service}.tar"
        info "  ${service}: $(du -h "${TMP_IMAGES}/${service}.tar.gz" | cut -f1)"
    done

    # Ingestion (Rust) — build context is project root
    if [ -f "services/ingestion/Cargo.toml" ]; then
        info "Building ingestion (Rust) for $PLATFORM..."
        docker buildx build \
            --platform "$PLATFORM" \
            -f "infra/docker/Dockerfile.ingestion.prod" \
            -t "orbital-sigint/ingestion:${IMAGE_TAG}" \
            --output "type=docker,dest=${TMP_IMAGES}/ingestion.tar" \
            .
        gzip -f "${TMP_IMAGES}/ingestion.tar"
        info "  ingestion: $(du -h "${TMP_IMAGES}/ingestion.tar.gz" | cut -f1)"
    else
        warn "Skipping ingestion build (no Cargo.toml)"
    fi
fi

# =====================================================================
# [3/8] Transfer images to cluster nodes
# =====================================================================
step "[3/8] Transferring images to cluster"

TMP_IMAGES="${TMP_IMAGES:-/tmp/orbital-images}"

# Map: image → target node IP
declare -A IMAGE_TARGETS
IMAGE_TARGETS[api]="$ADMIN_IP"
IMAGE_TARGETS[sources]="$ADMIN_IP"
IMAGE_TARGETS[frontend]="$ADMIN_IP"
IMAGE_TARGETS[inference]="$AI_IP"
IMAGE_TARGETS[ingestion]="$MASTER_IP"

for img in "${!IMAGE_TARGETS[@]}"; do
    target_ip="${IMAGE_TARGETS[$img]}"
    tarball="${TMP_IMAGES}/${img}.tar.gz"

    if [ ! -f "$tarball" ]; then
        warn "Skipping $img (no tarball at $tarball)"
        continue
    fi

    info "Sending $img → $(echo "$target_ip" | sed 's/10.0.20./nexus-/')..."
    scp -q "$tarball" "${SSH_USER}@${target_ip}:/tmp/orbital-${img}.tar.gz"
    ssh "${SSH_USER}@${target_ip}" "
        gunzip -f /tmp/orbital-${img}.tar.gz &&
        sudo k3s ctr images import /tmp/orbital-${img}.tar &&
        rm -f /tmp/orbital-${img}.tar
    "
    info "  $img imported"
done

# =====================================================================
# [4/8] Sync ML models to NFS
# =====================================================================
step "[4/8] Syncing models to NFS"

if [ -d "models" ] && [ "$(ls -A models/ 2>/dev/null)" ]; then
    rsync -avz --progress models/ "${SSH_USER}@${STORAGE_IP}:/mnt/nexus-nas/orbital-sigint/models/"
    info "Models synced"
else
    warn "No models/ directory or empty — skipping"
fi

# =====================================================================
# [5/8] Deploy Helm chart
# =====================================================================
step "[5/8] Deploying Helm chart"

# Copy Helm chart to nexus-master
info "Copying Helm chart to nexus-master..."
rsync -avz --delete infra/helm/orbital-sigint/ "${SSH_USER}@${MASTER_IP}:/tmp/helm-orbital/"

# Build Helm command
HELM_CMD="helm upgrade --install $HELM_RELEASE /tmp/helm-orbital/ \
    --namespace $NAMESPACE --create-namespace \
    --set imageTag=${IMAGE_TAG} \
    --set imagePullPolicy=IfNotPresent"

# Use custom values file if not default
if [ "$VALUES_FILE" != "infra/helm/orbital-sigint/values.yaml" ] && [ -f "$VALUES_FILE" ]; then
    scp -q "$VALUES_FILE" "${SSH_USER}@${MASTER_IP}:/tmp/helm-values.yaml"
    HELM_CMD="$HELM_CMD -f /tmp/helm-values.yaml"
fi

# Apply secrets overlay if provided
if [ -n "$SECRETS_FILE" ] && [ -f "$SECRETS_FILE" ]; then
    info "Applying secrets from $SECRETS_FILE"
    scp -q "$SECRETS_FILE" "${SSH_USER}@${MASTER_IP}:/tmp/helm-secrets.yaml"
    HELM_CMD="$HELM_CMD -f /tmp/helm-secrets.yaml"
fi

info "Running: helm upgrade --install $HELM_RELEASE ..."
ssh "${SSH_USER}@${MASTER_IP}" "$HELM_CMD"
info "Helm release deployed"

# =====================================================================
# [6/8] Wait for rollout
# =====================================================================
step "[6/8] Waiting for services to start"

KUBECTL="ssh ${SSH_USER}@${MASTER_IP} kubectl -n $NAMESPACE"

# Infrastructure first
info "Waiting for PostgreSQL..."
$KUBECTL rollout status deployment/postgres --timeout=120s

info "Waiting for Redis..."
$KUBECTL rollout status deployment/redis --timeout=60s

# Migration job (Helm pre-install/pre-upgrade hook)
info "Checking migration job..."
$KUBECTL wait --for=condition=complete job -l component=migration --timeout=120s 2>/dev/null || \
    warn "Migration job not found or already completed"

# Application services
info "Waiting for API..."
$KUBECTL rollout status deployment/api --timeout=120s

info "Waiting for inference..."
$KUBECTL rollout status deployment/inference --timeout=120s

info "Waiting for sources..."
$KUBECTL rollout status deployment/sources --timeout=60s

info "Waiting for frontend..."
$KUBECTL rollout status deployment/frontend --timeout=60s

info "Waiting for ingestion..."
$KUBECTL rollout status deployment/ingestion --timeout=60s

info "All deployments ready"

# =====================================================================
# [7/8] Seed initial data
# =====================================================================
step "[7/8] Seeding initial data"

# Register sensor nodes
info "Registering sensor nodes..."
$KUBECTL exec deploy/api -- python -c "
from services.db.engine import async_session_factory
from services.db.repository import upsert_node
import asyncio

async def seed():
    async with async_session_factory() as session:
        nodes = [
            ('nexus-master', 'pi5', 'nexus-master', ['database', 'redis', 'ingestion']),
            ('nexus-ai', 'pi5', 'nexus-ai', ['inference', 'ml']),
            ('nexus-ai2', 'pi5', 'nexus-ai2', ['inference', 'overflow']),
            ('nexus-storage', 'pi5', 'nexus-storage', ['nfs', 'archive']),
            ('nexus-admin', 'pi5', 'nexus-admin', ['api', 'sources', 'frontend']),
        ]
        for node_id, dtype, host, roles in nodes:
            await upsert_node(session, node_id=node_id, device_type=dtype, hostname=host, role=roles)
        await session.commit()
        print(f'Registered {len(nodes)} nodes')

asyncio.run(seed())
" 2>/dev/null || warn "Node seeding skipped (may need manual setup)"

# =====================================================================
# [8/8] Verification
# =====================================================================
step "[8/8] Verification"

echo ""
info "Pod status:"
$KUBECTL get pods -o wide
echo ""

info "Services:"
$KUBECTL get svc
echo ""

info "Persistent volumes:"
$KUBECTL get pvc
echo ""

# Health checks
info "Health checks:"

echo -n "  API (http://10.0.20.5:30768/health): "
if ssh "${SSH_USER}@${ADMIN_IP}" "curl -sf http://localhost:8768/health" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
else
    echo -e "${YELLOW}PENDING${NC} (may still be starting)"
fi

echo -n "  Inference (http://10.0.20.4:8501/health): "
if ssh "${SSH_USER}@${AI_IP}" "curl -sf http://localhost:8501/health" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
else
    echo -e "${YELLOW}PENDING${NC}"
fi

echo -n "  Frontend (http://10.0.20.5:30080): "
if ssh "${SSH_USER}@${ADMIN_IP}" "curl -sf http://localhost:80/nginx-health" &>/dev/null; then
    echo -e "${GREEN}OK${NC}"
else
    echo -e "${YELLOW}PENDING${NC}"
fi

echo ""
echo "  ╔═══════════════════════════════════════════════════════╗"
echo "  ║     Deployment Complete                               ║"
echo "  ╚═══════════════════════════════════════════════════════╝"
echo ""
info "Access points:"
echo "  Dashboard:  http://10.0.20.5:30080"
echo "  API:        http://10.0.20.5:30768"
echo "  API Docs:   http://10.0.20.5:30768/docs"
echo "  PostgreSQL: postgresql://orbital:***@10.0.20.3:30432/orbital_sigint"
echo "  Redis:      redis://10.0.20.3:30379"
echo ""
info "Trigger first sweep:"
echo "  curl -X POST http://10.0.20.5:30768/api/v1/sweeps/trigger"
