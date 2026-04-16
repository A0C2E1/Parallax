#!/bin/bash
# =============================================================================
# Bootstrap Entire Pi Cluster from ThinkStation
#
# Orchestrates the full cluster setup in order:
#   1. NFS server on nexus-storage
#   1.5. IPFS (Kubo) on nexus-storage
#   2. K3s server on nexus-master
#   3. K3s agents on nexus-ai, nexus-ai2, nexus-admin
#   4. WireGuard mesh VPN
#   5. Cluster verification
#
# Prerequisites:
#   - SSH key access to all nodes (ssh-copy-id pi@10.0.20.x)
#   - All Pi 5 nodes running Raspberry Pi OS 64-bit Lite (Bookworm)
#   - Physical network (VLAN 20) configured and reachable
#
# Usage:
#   SSH_USER=pi bash bootstrap-all.sh
# =============================================================================
set -euo pipefail

SSH_USER="${SSH_USER:-pi}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "============================================================"
echo "  Orbital SIGINT — Pi Cluster Bootstrap"
echo "============================================================"
echo ""
echo "SSH user: $SSH_USER"
echo ""

# Helper: copy scripts to a node and run
deploy_and_run() {
    local ip="$1"
    local script="$2"
    shift 2
    local args=("$@")

    scp -q "$SCRIPT_DIR/setup-nfs-client.sh" "$SCRIPT_DIR/$script" "${SSH_USER}@${ip}:/tmp/"
    ssh "${SSH_USER}@${ip}" "bash /tmp/$script ${args[*]}"
}

# ---- Step 1: NFS Server ----
echo "============================================================"
echo "[1/5] Setting up NFS on nexus-storage (10.0.20.11)"
echo "============================================================"
scp -q "$SCRIPT_DIR/setup-nfs-server.sh" "${SSH_USER}@10.0.20.11:/tmp/"
ssh "${SSH_USER}@10.0.20.11" "bash /tmp/setup-nfs-server.sh"
echo ""

# ---- Step 1.5: IPFS on nexus-storage ----
echo "============================================================"
echo "[1.5/5] Setting up IPFS on nexus-storage (10.0.20.11)"
echo "============================================================"
scp -q "$SCRIPT_DIR/setup-ipfs.sh" "${SSH_USER}@10.0.20.11:/tmp/"
ssh "${SSH_USER}@10.0.20.11" "bash /tmp/setup-ipfs.sh"
echo ""

# ---- Step 2: K3s Server (nexus-master) ----
echo "============================================================"
echo "[2/5] Bootstrapping nexus-master — K3s server (10.0.20.3)"
echo "============================================================"
deploy_and_run "10.0.20.3" "bootstrap-node.sh" "nexus-master"
echo ""

# Retrieve K3s join token
echo "Retrieving K3s join token..."
sleep 5
K3S_TOKEN=$(ssh "${SSH_USER}@10.0.20.3" "sudo cat /var/lib/rancher/k3s/server/node-token")

if [ -z "$K3S_TOKEN" ]; then
    echo "ERROR: Failed to retrieve K3s token from nexus-master"
    exit 1
fi
echo "K3s token obtained"
echo ""

# ---- Step 3: K3s Agents ----
echo "============================================================"
echo "[3/5] Bootstrapping K3s agent nodes"
echo "============================================================"

declare -A AGENTS
AGENTS[nexus-ai]="10.0.20.4"
AGENTS[nexus-ai2]="10.0.20.6"
AGENTS[nexus-admin]="10.0.20.5"

AGENT_ORDER=("nexus-ai" "nexus-ai2" "nexus-admin")

for node in "${AGENT_ORDER[@]}"; do
    ip="${AGENTS[$node]}"
    echo ""
    echo "--- $node ($ip) ---"
    deploy_and_run "$ip" "bootstrap-node.sh" "$node" "https://10.0.20.3:6443" "$K3S_TOKEN"
done
echo ""

# ---- Step 4: WireGuard Mesh ----
echo "============================================================"
echo "[4/5] Deploying WireGuard mesh VPN"
echo "============================================================"
cd "$REPO_ROOT"

if [ -f "infra/wireguard/generate-keys.sh" ]; then
    bash infra/wireguard/generate-keys.sh
    bash infra/wireguard/generate-configs.sh
    SSH_USER="$SSH_USER" bash infra/wireguard/deploy-wireguard.sh
else
    echo "WireGuard scripts not found — skipping"
fi
echo ""

# ---- Step 5: Verify Cluster ----
echo "============================================================"
echo "[5/5] Verifying cluster"
echo "============================================================"

echo ""
echo "K3s nodes:"
ssh "${SSH_USER}@10.0.20.3" "kubectl get nodes -o wide" 2>/dev/null || echo "  kubectl not ready yet"

echo ""
echo "IPFS on nexus-storage:"
ssh "${SSH_USER}@10.0.20.11" "IPFS_PATH=/mnt/nexus-nas/ipfs ipfs id -f='PeerID: <id>\n'" 2>/dev/null || echo "  IPFS not running"
ssh "${SSH_USER}@10.0.20.11" "curl -sf http://localhost:5001/api/v0/repo/stat 2>/dev/null | python3 -c 'import sys,json; d=json.load(sys.stdin); print(f\"  Repo: {d.get(\"RepoSize\",0)/1e6:.1f} MB, {d.get(\"NumObjects\",0)} objects\")'" 2>/dev/null || echo "  IPFS API not reachable"

echo ""
echo "NFS mounts on nexus-master:"
ssh "${SSH_USER}@10.0.20.3" "df -h | grep nfs" 2>/dev/null || echo "  no NFS mounts"

echo ""
echo "WireGuard peers on nexus-master:"
ssh "${SSH_USER}@10.0.20.3" "sudo wg show wg0 2>/dev/null | grep -c 'latest handshake'" 2>/dev/null || echo "  WireGuard not running"

echo ""
echo "============================================================"
echo "  Cluster Bootstrap Complete"
echo "============================================================"
echo ""
echo "Next steps:"
echo "  1. Copy kubeconfig to ThinkStation:"
echo "     scp ${SSH_USER}@10.0.20.3:/etc/rancher/k3s/k3s.yaml ~/.kube/orbital-sigint.yaml"
echo "     sed -i 's/127.0.0.1/10.0.20.3/' ~/.kube/orbital-sigint.yaml"
echo ""
echo "  2. Deploy Orbital SIGINT services:"
echo "     export KUBECONFIG=~/.kube/orbital-sigint.yaml"
echo "     helm install orbital infra/helm/orbital-sigint -n orbital-sigint --create-namespace"
echo ""
echo "  3. Access dashboard:"
echo "     http://10.0.20.5:30080"
