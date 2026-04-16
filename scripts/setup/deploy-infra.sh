#!/usr/bin/env bash
#
# deploy-infra.sh — Deploy orbital-sigint infrastructure to K3s
#
# Deploys PostgreSQL 16 + PostGIS, Redis 7, and NFS volumes to the
# orbital-sigint namespace on the K3s cluster (nexus-master).
#
# Prerequisites:
#   - kubectl configured with access to the K3s cluster
#   - SSH access to nexus-master (10.0.20.3) for host directory creation
#   - NFS exports configured on nexus-storage (10.0.20.11)
#
# Usage:
#   ./scripts/setup/deploy-infra.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
K3S_DIR="$PROJECT_ROOT/infra/k3s"

NEXUS_MASTER="10.0.20.3"
NEXUS_STORAGE="10.0.20.11"
NAMESPACE="orbital-sigint"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }

# -------------------------------------------------------------------
# Preflight checks
# -------------------------------------------------------------------
info "Running preflight checks..."

if ! command -v kubectl &>/dev/null; then
    error "kubectl not found in PATH"
    exit 1
fi

if ! kubectl cluster-info &>/dev/null; then
    error "Cannot connect to Kubernetes cluster — check your kubeconfig"
    exit 1
fi

info "Cluster connection verified"

# -------------------------------------------------------------------
# Step 1: Create host directories on nexus-master
# -------------------------------------------------------------------
info "Creating host directories on nexus-master ($NEXUS_MASTER)..."

if ssh -o ConnectTimeout=5 "root@$NEXUS_MASTER" true 2>/dev/null; then
    ssh "root@$NEXUS_MASTER" bash -s <<'REMOTE_SCRIPT'
        set -euo pipefail
        mkdir -p /var/lib/orbital-sigint/postgres
        mkdir -p /var/lib/orbital-sigint/redis
        chmod 750 /var/lib/orbital-sigint/postgres
        chmod 750 /var/lib/orbital-sigint/redis
        echo "Host directories created on $(hostname)"
REMOTE_SCRIPT
    info "Host directories created"
else
    warn "Cannot SSH to nexus-master — ensure these directories exist:"
    warn "  /var/lib/orbital-sigint/postgres"
    warn "  /var/lib/orbital-sigint/redis"
fi

# -------------------------------------------------------------------
# Step 2: Document required NFS exports
# -------------------------------------------------------------------
info "NFS exports required on nexus-storage ($NEXUS_STORAGE):"
echo "  /mnt/nexus-nas/orbital-sigint/raw"
echo "  /mnt/nexus-nas/orbital-sigint/models"
echo "  /mnt/nexus-nas/orbital-sigint/replay"
echo ""
warn "Verify these NFS paths exist and are exported before continuing."
warn "Example /etc/exports entries:"
echo "  /mnt/nexus-nas/orbital-sigint/raw    10.0.20.0/24(rw,sync,no_subtree_check,no_root_squash)"
echo "  /mnt/nexus-nas/orbital-sigint/models 10.0.20.0/24(rw,sync,no_subtree_check,no_root_squash)"
echo "  /mnt/nexus-nas/orbital-sigint/replay 10.0.20.0/24(rw,sync,no_subtree_check,no_root_squash)"
echo ""

# -------------------------------------------------------------------
# Step 3: Apply all K3s manifests
# -------------------------------------------------------------------
info "Applying K3s manifests..."

# Namespace first (kustomize handles it, but explicit is safer for ordering)
kubectl apply -f "$K3S_DIR/namespace.yaml"
info "Namespace '$NAMESPACE' created"

# Apply all resources via kustomize
kubectl apply -k "$K3S_DIR"
info "All manifests applied"

# -------------------------------------------------------------------
# Step 4: Wait for PostgreSQL to be ready
# -------------------------------------------------------------------
info "Waiting for PostgreSQL pod to be ready (timeout: 120s)..."

if kubectl wait --namespace "$NAMESPACE" \
    --for=condition=ready pod \
    --selector=app.kubernetes.io/name=postgres \
    --timeout=120s; then
    info "PostgreSQL is ready"
else
    error "PostgreSQL pod did not become ready within 120s"
    kubectl get pods -n "$NAMESPACE" -l app.kubernetes.io/name=postgres
    exit 1
fi

# -------------------------------------------------------------------
# Step 5: Wait for Redis to be ready
# -------------------------------------------------------------------
info "Waiting for Redis pod to be ready (timeout: 60s)..."

if kubectl wait --namespace "$NAMESPACE" \
    --for=condition=ready pod \
    --selector=app.kubernetes.io/name=redis \
    --timeout=60s; then
    info "Redis is ready"
else
    error "Redis pod did not become ready within 60s"
    kubectl get pods -n "$NAMESPACE" -l app.kubernetes.io/name=redis
    exit 1
fi

# -------------------------------------------------------------------
# Step 6: Run PostgreSQL init job (extensions)
# -------------------------------------------------------------------
info "Running PostgreSQL init job (postgis, uuid-ossp, pg_trgm)..."

# Delete previous job run if it exists (jobs are immutable)
kubectl delete job postgres-init -n "$NAMESPACE" --ignore-not-found=true

# Re-apply just the init job
kubectl apply -f "$K3S_DIR/postgres/init-job.yaml"

info "Waiting for init job to complete (timeout: 60s)..."
if kubectl wait --namespace "$NAMESPACE" \
    --for=condition=complete job/postgres-init \
    --timeout=60s; then
    info "PostgreSQL extensions installed"
else
    error "Init job did not complete within 60s"
    kubectl logs -n "$NAMESPACE" job/postgres-init --all-containers
    exit 1
fi

# -------------------------------------------------------------------
# Step 7: Status summary
# -------------------------------------------------------------------
echo ""
echo "=============================================="
info "orbital-sigint infrastructure deployed"
echo "=============================================="
echo ""

echo "Pods:"
kubectl get pods -n "$NAMESPACE" -o wide
echo ""

echo "Services:"
kubectl get svc -n "$NAMESPACE"
echo ""

echo "Persistent Volumes:"
kubectl get pv -l app.kubernetes.io/part-of=orbital-sigint
echo ""

echo "Persistent Volume Claims:"
kubectl get pvc -n "$NAMESPACE"
echo ""

info "Connection strings:"
echo "  PostgreSQL (cluster):  postgresql://orbital:***@postgres.$NAMESPACE.svc.cluster.local:5432/orbital_sigint"
echo "  PostgreSQL (dev):      postgresql://orbital:***@$NEXUS_MASTER:30432/orbital_sigint"
echo "  Redis (cluster):       redis://redis.$NAMESPACE.svc.cluster.local:6379/0"
echo "  Redis (dev):           redis://$NEXUS_MASTER:30379/0"
echo ""
info "Next steps:"
echo "  1. Run alembic migrations: make migrate"
echo "  2. Deploy application services"
