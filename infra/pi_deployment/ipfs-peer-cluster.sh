#!/bin/bash
# =============================================================================
# IPFS Cluster Peering — configure direct peering between nodes
#
# Run from ThinkStation after setup-ipfs.sh has completed on nexus-storage.
# Adds nexus-storage as a bootstrap peer on any other node that runs IPFS,
# ensuring content is always discoverable within the cluster.
#
# For the default deployment only nexus-storage runs IPFS (it holds all
# archival data on NFS). This script is useful if you later add IPFS to
# nexus-ai or nexus-admin for redundancy.
#
# Usage: SSH_USER=pi bash ipfs-peer-cluster.sh [node-ip ...]
#
# Examples:
#   bash ipfs-peer-cluster.sh                   # just print bootstrap address
#   bash ipfs-peer-cluster.sh 10.0.20.4         # peer nexus-ai
#   bash ipfs-peer-cluster.sh 10.0.20.4 10.0.20.5  # peer nexus-ai + nexus-admin
# =============================================================================
set -euo pipefail

SSH_USER="${SSH_USER:-pi}"
STORAGE_IP="10.0.20.11"
IPFS_PATH="/mnt/nexus-nas/ipfs"

echo "=== IPFS Cluster Peering ==="
echo ""

# ---- Get nexus-storage peer ID ----

echo "Querying nexus-storage peer ID..."
STORAGE_PEER_ID=$(ssh "${SSH_USER}@${STORAGE_IP}" \
    "IPFS_PATH=${IPFS_PATH} ipfs id -f='<id>'" 2>/dev/null)

if [ -z "$STORAGE_PEER_ID" ]; then
    echo "ERROR: Could not retrieve peer ID from nexus-storage (${STORAGE_IP})"
    echo "  Is IPFS running?  ssh ${SSH_USER}@${STORAGE_IP} systemctl status ipfs"
    exit 1
fi

BOOTSTRAP_ADDR="/ip4/${STORAGE_IP}/tcp/4001/p2p/${STORAGE_PEER_ID}"

echo "  Peer ID: ${STORAGE_PEER_ID}"
echo "  Bootstrap: ${BOOTSTRAP_ADDR}"
echo ""

# ---- Peer additional nodes if specified ----

NODES=("$@")

if [ ${#NODES[@]} -eq 0 ]; then
    echo "No target nodes specified. To peer a node:"
    echo ""
    echo "  # On the node:"
    echo "  ipfs bootstrap add ${BOOTSTRAP_ADDR}"
    echo "  ipfs swarm connect ${BOOTSTRAP_ADDR}"
    echo ""
    echo "  # Or remotely:"
    echo "  bash ipfs-peer-cluster.sh 10.0.20.4"
    echo ""
    exit 0
fi

for NODE_IP in "${NODES[@]}"; do
    echo "--- Peering ${NODE_IP} with nexus-storage ---"

    # Check if IPFS is running on the target
    if ! ssh "${SSH_USER}@${NODE_IP}" "command -v ipfs" &>/dev/null; then
        echo "  [skip] ipfs not installed on ${NODE_IP}"
        continue
    fi

    # Add nexus-storage as bootstrap peer
    ssh "${SSH_USER}@${NODE_IP}" "ipfs bootstrap add ${BOOTSTRAP_ADDR}" 2>/dev/null \
        && echo "  [added] bootstrap peer" \
        || echo "  [error] bootstrap add failed"

    # Attempt direct connection
    ssh "${SSH_USER}@${NODE_IP}" "ipfs swarm connect ${BOOTSTRAP_ADDR}" 2>/dev/null \
        && echo "  [connected] swarm connect succeeded" \
        || echo "  [warn] swarm connect failed (node may not be online yet)"

    # Verify peering
    PEERS=$(ssh "${SSH_USER}@${NODE_IP}" "ipfs swarm peers 2>/dev/null | grep -c ${STORAGE_IP}" || echo "0")
    echo "  [verify] ${PEERS} active connection(s) to nexus-storage"
    echo ""
done

echo "=== Peering Complete ==="
echo ""
echo "Verify from any node:"
echo "  ipfs swarm peers | grep ${STORAGE_IP}"
echo "  ipfs pin ls --type=recursive | wc -l"
