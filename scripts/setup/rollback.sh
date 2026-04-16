#!/bin/bash
# =============================================================================
# Helm Rollback — Orbital SIGINT Systems
#
# Rolls back the Helm release to a previous revision.  Shows the revision
# history first so you can choose the target.
#
# Usage:
#   bash scripts/setup/rollback.sh            # Interactive — prompts for revision
#   bash scripts/setup/rollback.sh 5          # Rollback to revision 5
#   bash scripts/setup/rollback.sh --prev     # Rollback to the immediately previous revision
#
# Environment:
#   SSH_USER   SSH username (default: pi)
# =============================================================================
set -euo pipefail

SSH_USER="${SSH_USER:-pi}"
MASTER_IP="10.0.20.3"
ADMIN_IP="10.0.20.5"
NAMESPACE="orbital-sigint"
RELEASE="orbital"

echo "============================================================"
echo "  Orbital SIGINT — Helm Rollback"
echo "============================================================"
echo ""

# ---- Show recent history ----

echo "Recent Helm revisions:"
echo ""
ssh "${SSH_USER}@${MASTER_IP}" \
    "helm history ${RELEASE} -n ${NAMESPACE} --max 10" 2>/dev/null || {
    echo "ERROR: Cannot reach nexus-master or release not found"
    exit 1
}
echo ""

# ---- Determine target revision ----

if [ "${1:-}" = "--prev" ]; then
    # Rollback to the immediately previous revision
    CURRENT=$(ssh "${SSH_USER}@${MASTER_IP}" \
        "helm history ${RELEASE} -n ${NAMESPACE} --max 1 -o json \
         | jq -r '.[0].revision'" 2>/dev/null)
    TARGET_REVISION=$((CURRENT - 1))
    echo "Current revision: ${CURRENT}"
    echo "Rolling back to: ${TARGET_REVISION}"
elif [ -n "${1:-}" ]; then
    TARGET_REVISION="$1"
else
    echo -n "Enter revision number to rollback to: "
    read -r TARGET_REVISION
fi

if [ -z "${TARGET_REVISION}" ] || [ "${TARGET_REVISION}" -lt 1 ] 2>/dev/null; then
    echo "ERROR: Invalid revision number: ${TARGET_REVISION:-empty}"
    exit 1
fi

# ---- Confirm ----

echo ""
echo "  Target revision: ${TARGET_REVISION}"
echo ""
echo -n "Proceed with rollback? (y/N) "
read -r CONFIRM

if [ "${CONFIRM}" != "y" ] && [ "${CONFIRM}" != "Y" ]; then
    echo "Aborted."
    exit 0
fi

# ---- Perform rollback ----

echo ""
echo "Rolling back to revision ${TARGET_REVISION}..."
ssh "${SSH_USER}@${MASTER_IP}" \
    "helm rollback ${RELEASE} ${TARGET_REVISION} -n ${NAMESPACE} \
     --wait --timeout 120s"

echo ""
echo "Waiting for pods to stabilise..."
sleep 10

# ---- Verify ----

echo ""
echo "Pod status:"
ssh "${SSH_USER}@${MASTER_IP}" \
    "kubectl -n ${NAMESPACE} get pods -o wide"

echo ""
echo -n "API health: "
if ssh "${SSH_USER}@${ADMIN_IP}" \
    "curl -sf http://localhost:8768/health" > /dev/null 2>&1; then
    echo "OK"
else
    echo "FAILED — check pod logs"
fi

echo ""
echo "Current Helm revision:"
ssh "${SSH_USER}@${MASTER_IP}" \
    "helm history ${RELEASE} -n ${NAMESPACE} --max 3"

echo ""
echo "============================================================"
echo "  Rollback Complete"
echo "============================================================"
