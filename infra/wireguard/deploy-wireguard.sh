#!/bin/bash
# =============================================================================
# Deploy WireGuard configs to all Pi nodes and activate the mesh
#
# For each node:
#   1. Install wireguard-tools if missing
#   2. Copy the generated wg0.conf
#   3. Enable and start the wg-quick@wg0 service
#   4. Verify peer connectivity
#
# Usage:
#   ./deploy-wireguard.sh                  # Deploy to all nodes
#   SSH_USER=admin ./deploy-wireguard.sh   # Custom SSH user
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CONF_DIR="${SCRIPT_DIR}/configs"
SSH_USER="${SSH_USER:-pi}"

declare -A NODES
NODES[nexus-master]="10.0.20.3"
NODES[nexus-ai]="10.0.20.4"
NODES[nexus-ai2]="10.0.20.6"
NODES[nexus-storage]="10.0.20.11"
NODES[nexus-admin]="10.0.20.5"

NODE_ORDER=("nexus-master" "nexus-ai" "nexus-ai2" "nexus-storage" "nexus-admin")

echo "=== WireGuard Mesh Deployment ==="
echo "SSH user: ${SSH_USER}"
echo ""

DEPLOYED=0
FAILED=0

for node in "${NODE_ORDER[@]}"; do
    ip="${NODES[$node]}"
    conf="$CONF_DIR/${node}.conf"

    if [ ! -f "$conf" ]; then
        echo "  [SKIP] $node: no config file (run generate-configs.sh first)"
        continue
    fi

    echo "--- Deploying to $node ($ip) ---"

    # Install WireGuard if not present
    if ! ssh "${SSH_USER}@${ip}" "command -v wg &>/dev/null" 2>/dev/null; then
        echo "  Installing wireguard-tools..."
        ssh "${SSH_USER}@${ip}" "sudo apt-get update -qq && sudo apt-get install -y -qq wireguard-tools" 2>/dev/null
    fi

    # Stop existing WireGuard if running (to avoid conflicts)
    ssh "${SSH_USER}@${ip}" "sudo systemctl stop wg-quick@wg0 2>/dev/null || true"

    # Copy config
    scp -q "$conf" "${SSH_USER}@${ip}:/tmp/wg0.conf"
    ssh "${SSH_USER}@${ip}" "sudo mv /tmp/wg0.conf /etc/wireguard/wg0.conf && sudo chmod 600 /etc/wireguard/wg0.conf"

    # Enable and start
    if ssh "${SSH_USER}@${ip}" "sudo systemctl enable wg-quick@wg0 && sudo systemctl start wg-quick@wg0" 2>/dev/null; then
        echo "  [OK] $node: WireGuard active"
        DEPLOYED=$((DEPLOYED + 1))
    else
        echo "  [FAIL] $node: WireGuard failed to start"
        FAILED=$((FAILED + 1))
    fi
    echo ""
done

echo "=== Deployment Summary ==="
echo "  Deployed: $DEPLOYED"
echo "  Failed:   $FAILED"
echo ""

if [ $DEPLOYED -eq 0 ]; then
    echo "No nodes deployed. Exiting."
    exit 1
fi

# Wait for handshakes to establish
echo "Waiting 10s for handshakes to establish..."
sleep 10

echo ""
echo "=== Mesh Connectivity Verification ==="
for node in "${NODE_ORDER[@]}"; do
    ip="${NODES[$node]}"
    echo -n "  $node: "
    PEERS=$(ssh "${SSH_USER}@${ip}" "sudo wg show wg0 2>/dev/null | grep -c 'latest handshake'" 2>/dev/null || echo "0")
    TOTAL=$((${#NODE_ORDER[@]} - 1))
    if [ "$PEERS" -eq "$TOTAL" ]; then
        echo "${PEERS}/${TOTAL} peers connected"
    elif [ "$PEERS" -gt "0" ]; then
        echo "${PEERS}/${TOTAL} peers connected (partial mesh)"
    else
        echo "NO PEERS — check firewall/routing"
    fi
done

echo ""
echo "To check a specific node:"
echo "  ssh ${SSH_USER}@10.0.20.3 'sudo wg show wg0'"
