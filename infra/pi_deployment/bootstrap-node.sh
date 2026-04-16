#!/bin/bash
# =============================================================================
# Bootstrap a Pi 5 Node for the Orbital SIGINT Cluster
#
# Run on each Pi after flashing Raspberry Pi OS (64-bit Lite, Bookworm).
# Installs system packages, configures cgroups, installs K3s, and sets up NFS.
#
# Usage:
#   bash bootstrap-node.sh nexus-master                              # K3s server
#   bash bootstrap-node.sh nexus-ai https://10.0.20.3:6443 <token>  # K3s agent
# =============================================================================
set -euo pipefail

NODE_NAME="${1:-$(hostname)}"
K3S_SERVER="${2:-https://10.0.20.3:6443}"
K3S_TOKEN="${3:-}"

echo "=== Bootstrapping $NODE_NAME ==="
echo ""

# ---- System update ----
echo "[1/6] System update..."
sudo apt-get update -qq && sudo apt-get upgrade -y -qq

# ---- Essential packages ----
echo "[2/6] Installing packages..."
sudo apt-get install -y \
    git curl wget vim htop iotop \
    python3 python3-pip python3-venv \
    nfs-common wireguard-tools \
    build-essential libpq-dev \
    jq net-tools

# Install linux-modules-extra for WireGuard kernel module (Pi OS specific)
sudo apt-get install -y linux-modules-extra-raspi 2>/dev/null || true

# ---- Set hostname ----
echo "[3/6] Setting hostname to $NODE_NAME..."
sudo hostnamectl set-hostname "$NODE_NAME"

# Update /etc/hosts if needed
if ! grep -q "$NODE_NAME" /etc/hosts; then
    echo "127.0.1.1 $NODE_NAME" | sudo tee -a /etc/hosts > /dev/null
fi

# ---- Configure cgroups (required for K3s on Pi OS) ----
echo "[4/6] Configuring cgroups..."
CMDLINE="/boot/firmware/cmdline.txt"
if [ ! -f "$CMDLINE" ]; then
    CMDLINE="/boot/cmdline.txt"
fi

if [ -f "$CMDLINE" ]; then
    if ! grep -q "cgroup_memory=1" "$CMDLINE"; then
        sudo sed -i 's/$/ cgroup_memory=1 cgroup_enable=memory/' "$CMDLINE"
        echo "  Cgroups enabled in $CMDLINE"
        NEEDS_REBOOT=true
    else
        echo "  Cgroups already configured"
    fi
else
    echo "  WARNING: cmdline.txt not found — cgroups may need manual configuration"
fi

# ---- Install K3s ----
echo "[5/6] Installing K3s..."

if [ "$NODE_NAME" = "nexus-master" ]; then
    echo "  Role: K3s SERVER (control plane)"
    curl -sfL https://get.k3s.io | sh -s - server \
        --write-kubeconfig-mode 644 \
        --disable traefik \
        --node-name "$NODE_NAME"

    # Wait for K3s to be ready
    echo "  Waiting for K3s server..."
    until sudo kubectl get nodes &>/dev/null; do
        sleep 2
    done

    echo ""
    echo "  K3s server token (save this for agent nodes):"
    echo "  $(sudo cat /var/lib/rancher/k3s/server/node-token)"
    echo ""
    echo "  Kubeconfig: /etc/rancher/k3s/k3s.yaml"
else
    if [ -z "$K3S_TOKEN" ]; then
        echo "  ERROR: K3S_TOKEN required for agent nodes"
        echo "  Get it from nexus-master:"
        echo "    ssh pi@10.0.20.3 'sudo cat /var/lib/rancher/k3s/server/node-token'"
        exit 1
    fi

    echo "  Role: K3s AGENT (joining $K3S_SERVER)"
    curl -sfL https://get.k3s.io | \
        K3S_URL="$K3S_SERVER" \
        K3S_TOKEN="$K3S_TOKEN" \
        sh -s - agent --node-name "$NODE_NAME"
fi

# ---- Set up NFS client ----
echo "[6/6] Setting up NFS client..."
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$SCRIPT_DIR/setup-nfs-client.sh" ]; then
    bash "$SCRIPT_DIR/setup-nfs-client.sh"
else
    echo "  setup-nfs-client.sh not found — skipping NFS setup"
    echo "  Run manually: bash setup-nfs-client.sh 10.0.20.11"
fi

echo ""
echo "=== $NODE_NAME Bootstrap Complete ==="
echo ""

if [ "${NEEDS_REBOOT:-false}" = "true" ]; then
    echo "REBOOT REQUIRED for cgroup changes to take effect."
    echo "Run: sudo reboot"
fi

echo "Verify cluster membership from nexus-master:"
echo "  ssh pi@10.0.20.3 'kubectl get nodes -o wide'"
