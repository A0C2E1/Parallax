#!/bin/bash
# =============================================================================
# Emergency Restart — Orbital SIGINT Systems
#
# Restarts all service deployments without redeploying or changing the image.
# Use this when pods are in CrashLoopBackOff, stuck, or exhibiting transient
# errors that a fresh start would fix.
#
# This does NOT change the deployed version — it just cycles the pods.
#
# Usage:
#   bash scripts/setup/emergency-restart.sh           # Restart all services
#   bash scripts/setup/emergency-restart.sh api       # Restart only the API
#   bash scripts/setup/emergency-restart.sh api sources  # Restart API + sources
#
# Environment:
#   SSH_USER   SSH username (default: pi)
# =============================================================================
set -euo pipefail

SSH_USER="${SSH_USER:-pi}"
MASTER_IP="10.0.20.3"
ADMIN_IP="10.0.20.5"
NAMESPACE="orbital-sigint"

ALL_DEPLOYMENTS="api sources inference ingestion frontend"

echo "============================================================"
echo "  Orbital SIGINT — Emergency Restart"
echo "============================================================"
echo ""

# ---- Determine which services to restart ----

if [ $# -gt 0 ]; then
    TARGETS="$*"
else
    TARGETS="$ALL_DEPLOYMENTS"
fi

# ---- Show current state ----

echo "Current pod status:"
ssh "${SSH_USER}@${MASTER_IP}" \
    "kubectl -n ${NAMESPACE} get pods -o wide" 2>/dev/null || {
    echo "ERROR: Cannot reach cluster"
    exit 1
}
echo ""

# ---- Restart deployments ----

for deploy in $TARGETS; do
    echo -n "Restarting ${deploy}... "
    if ssh "${SSH_USER}@${MASTER_IP}" \
        "kubectl -n ${NAMESPACE} rollout restart deployment/${deploy}" 2>/dev/null; then
        echo "done"
    else
        echo "skipped (deployment not found)"
    fi
done

echo ""
echo "Waiting for rollout..."
for deploy in $TARGETS; do
    ssh "${SSH_USER}@${MASTER_IP}" \
        "kubectl -n ${NAMESPACE} rollout status deployment/${deploy} \
         --timeout=60s 2>/dev/null" || echo "  ${deploy}: timeout (may still be starting)"
done

echo ""
echo "Pod status after restart:"
ssh "${SSH_USER}@${MASTER_IP}" \
    "kubectl -n ${NAMESPACE} get pods -o wide"

echo ""
echo -n "API health: "
for i in $(seq 1 6); do
    if ssh "${SSH_USER}@${ADMIN_IP}" \
        "curl -sf http://localhost:8768/health" > /dev/null 2>&1; then
        echo "OK"
        break
    fi
    if [ "$i" -eq 6 ]; then
        echo "FAILED after 30s — check logs"
    else
        sleep 5
    fi
done

echo ""
echo "============================================================"
echo "  Emergency Restart Complete"
echo "============================================================"
echo ""
echo "If problems persist:"
echo "  1. Check logs: ssh pi@${MASTER_IP} 'kubectl -n ${NAMESPACE} logs deploy/api'"
echo "  2. Rollback:   bash scripts/setup/rollback.sh --prev"
echo "  3. Full redeploy: bash scripts/setup/deploy-production.sh"
