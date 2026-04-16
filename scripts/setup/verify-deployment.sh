#!/bin/bash
# =============================================================================
# Post-Deployment Verification — Orbital SIGINT Systems
#
# Comprehensive check of all cluster components after deployment.
# Run from the ThinkStation after deploy-production.sh completes.
#
# Checks:
#   1. K3s cluster (nodes, namespace, pods)
#   2. Core infrastructure (PostgreSQL, PostGIS, Redis, NFS)
#   3. Services (API, inference, frontend, ingestion)
#   4. WireGuard mesh
#   5. Database schema
#   6. Data flow smoke test (trigger sweep, verify observations)
#
# Usage:
#   bash scripts/setup/verify-deployment.sh
#   SSH_USER=admin bash scripts/setup/verify-deployment.sh
# =============================================================================
set -euo pipefail

SSH_USER="${SSH_USER:-pi}"
MASTER="10.0.20.3"
ADMIN="10.0.20.5"
AI="10.0.20.4"
STORAGE="10.0.20.11"
NAMESPACE="orbital-sigint"

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

PASS=0
FAIL=0
SKIP=0

check() {
    local name="$1"
    shift
    local cmd="$*"
    printf "  %-40s " "$name"
    if eval "$cmd" > /dev/null 2>&1; then
        echo -e "${GREEN}PASS${NC}"
        ((PASS++))
    else
        echo -e "${RED}FAIL${NC}"
        ((FAIL++))
    fi
}

skip() {
    local name="$1"
    printf "  %-40s " "$name"
    echo -e "${YELLOW}SKIP${NC}"
    ((SKIP++))
}

echo ""
echo "  ╔═══════════════════════════════════════════════════════╗"
echo "  ║   Orbital SIGINT — Deployment Verification            ║"
echo "  ╚═══════════════════════════════════════════════════════╝"
echo ""

# ---- [1] K3s Cluster ----
echo "[1] K3s Cluster"
check "K3s API reachable" \
    "ssh ${SSH_USER}@${MASTER} 'kubectl cluster-info' 2>/dev/null"
check "All nodes Ready" \
    "ssh ${SSH_USER}@${MASTER} 'kubectl get nodes --no-headers | grep -v NotReady | grep -c Ready' | grep -qE '^[4-9]|^[1-9][0-9]'"
check "Namespace exists" \
    "ssh ${SSH_USER}@${MASTER} 'kubectl get ns ${NAMESPACE}' 2>/dev/null"
check "All pods running" \
    "test \$(ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} get pods --no-headers 2>/dev/null | grep -v Completed | grep -vc Running') -eq 0"

echo ""
echo "[2] Core Infrastructure"
check "PostgreSQL responding" \
    "ssh ${SSH_USER}@${MASTER} 'pg_isready -h localhost -p 5432 -U orbital 2>/dev/null || kubectl -n ${NAMESPACE} exec deploy/postgres -- pg_isready -U orbital'"
check "PostGIS extension" \
    "ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} exec deploy/postgres -- psql -U orbital -d orbital_sigint -t -c \"SELECT PostGIS_Version()\"' 2>/dev/null | grep -q '[0-9]'"
check "Redis responding" \
    "ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} exec deploy/redis -- redis-cli ping' 2>/dev/null | grep -q PONG"
check "NFS exports active" \
    "ssh ${SSH_USER}@${STORAGE} 'showmount -e localhost 2>/dev/null | grep -q orbital-sigint'"
check "NFS mounted on admin" \
    "ssh ${SSH_USER}@${ADMIN} 'mount | grep -q nfs || ls /mnt/nfs/raw/ >/dev/null 2>&1'"

echo ""
echo "[3] Application Services"
check "API health" \
    "curl -sf http://${ADMIN}:30768/health | grep -q healthy"
check "API docs accessible" \
    "curl -sf http://${ADMIN}:30768/docs | grep -qi swagger"
check "Inference health" \
    "curl -sf http://${AI}:8501/health 2>/dev/null || ssh ${SSH_USER}@${AI} 'curl -sf http://localhost:8501/health' 2>/dev/null"
check "Frontend serving" \
    "curl -sf http://${ADMIN}:30080/ | grep -q html"

# Ingestion — may fail if not deployed
check "Ingestion service" \
    "ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} get deploy/ingestion --no-headers 2>/dev/null | grep -q 1/1' 2>/dev/null"

echo ""
echo "[4] WireGuard Mesh"
for node_label in "master:${MASTER}" "ai:${AI}" "storage:${STORAGE}" "admin:${ADMIN}"; do
    label="${node_label%%:*}"
    ip="${node_label##*:}"
    check "WireGuard on nexus-${label}" \
        "ssh ${SSH_USER}@${ip} 'sudo wg show wg0 2>/dev/null | grep -q interface'"
done

echo ""
echo "[5] Database Schema"
PSQL_CMD="kubectl -n ${NAMESPACE} exec deploy/postgres -- psql -U orbital -d orbital_sigint -t -c"
check "observations table" \
    "ssh ${SSH_USER}@${MASTER} '${PSQL_CMD} \"SELECT count(*) FROM observations\"' 2>/dev/null"
check "candidate_events table" \
    "ssh ${SSH_USER}@${MASTER} '${PSQL_CMD} \"SELECT count(*) FROM candidate_events\"' 2>/dev/null"
check "sensor_nodes seeded" \
    "ssh ${SSH_USER}@${MASTER} '${PSQL_CMD} \"SELECT count(*) FROM sensor_nodes\"' 2>/dev/null | tr -d ' ' | grep -qE '^[1-9]'"
check "sweep_records table" \
    "ssh ${SSH_USER}@${MASTER} '${PSQL_CMD} \"SELECT count(*) FROM sweep_records\"' 2>/dev/null"

echo ""
echo "[6] Data Flow Smoke Test"

# Trigger a sweep
printf "  %-40s " "Trigger sweep"
SWEEP_RESP=$(curl -sf -X POST "http://${ADMIN}:30768/api/v1/sweeps/trigger" 2>/dev/null || echo "")
if echo "$SWEEP_RESP" | grep -qE "sweep_id|accepted|200"; then
    echo -e "${GREEN}PASS${NC}"
    ((PASS++))

    echo "  Waiting 45s for sweep to complete..."
    sleep 45

    check "Observations ingested" \
        "curl -sf 'http://${ADMIN}:30768/api/v1/observations?limit=1' | grep -q observation_id"
    check "GeoJSON endpoint" \
        "curl -sf 'http://${ADMIN}:30768/api/v1/geojson/observations?limit=10' | grep -q FeatureCollection"
    check "Rules evaluated" \
        "curl -sf 'http://${ADMIN}:30768/api/v1/rules/stats' | grep -q total_evaluations"
else
    echo -e "${RED}FAIL${NC}"
    ((FAIL++))
    skip "Observations ingested"
    skip "GeoJSON endpoint"
    skip "Rules evaluated"
fi

# Health cluster endpoint (from the new monitor)
echo ""
echo "[7] Cluster Monitor"
check "Cluster health endpoint" \
    "curl -sf 'http://${ADMIN}:30768/api/v1/health/cluster' | grep -q nexus-master"
check "SDR status endpoint" \
    "curl -sf 'http://${ADMIN}:30768/api/v1/sdr/status' | grep -q devices"

# ---- Summary ----
echo ""
echo "============================================================"
TOTAL=$((PASS + FAIL + SKIP))
echo -e "  Results: ${GREEN}${PASS} passed${NC}, ${RED}${FAIL} failed${NC}, ${YELLOW}${SKIP} skipped${NC} (${TOTAL} total)"
echo "============================================================"

if [ "$FAIL" -gt 0 ]; then
    echo ""
    echo -e "${RED}DEPLOYMENT HAS ISSUES${NC} — review failed checks above"
    echo ""
    echo "Debug commands:"
    echo "  ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} get pods'"
    echo "  ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} describe pod <name>'"
    echo "  ssh ${SSH_USER}@${MASTER} 'kubectl -n ${NAMESPACE} logs deploy/<service>'"
    exit 1
else
    echo ""
    echo -e "${GREEN}ALL CHECKS PASSED${NC} — deployment verified"
fi
