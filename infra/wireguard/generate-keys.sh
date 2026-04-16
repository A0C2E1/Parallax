#!/bin/bash
# =============================================================================
# Generate WireGuard key pairs for all cluster nodes
#
# Creates private/public key pairs in keys/ directory.
# Existing keys are preserved (idempotent).
#
# Requires: wireguard-tools (wg command)
# =============================================================================
set -euo pipefail

NODES=("nexus-master" "nexus-ai" "nexus-ai2" "nexus-storage" "nexus-admin")
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
KEY_DIR="${SCRIPT_DIR}/keys"

mkdir -p "$KEY_DIR"

echo "=== WireGuard Key Generation ==="
echo ""

for node in "${NODES[@]}"; do
    if [ -f "$KEY_DIR/${node}.key" ]; then
        echo "  [exists] $node"
    else
        wg genkey | tee "$KEY_DIR/${node}.key" | wg pubkey > "$KEY_DIR/${node}.pub"
        chmod 600 "$KEY_DIR/${node}.key"
        echo "  [created] $node"
    fi
done

echo ""
echo "Public keys:"
for node in "${NODES[@]}"; do
    echo "  $node: $(cat "$KEY_DIR/${node}.pub")"
done

echo ""
echo "IMPORTANT: keys/*.key are private — ensure they are in .gitignore"
echo "           keys/*.pub are safe to share and commit"
