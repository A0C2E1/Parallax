#!/bin/bash
# =============================================================================
# IPFS (Kubo) Setup — run ON nexus-storage (10.0.20.11)
#
# Installs Kubo (go-ipfs), initializes a repo on NFS, configures for
# low-power server use, and creates a systemd service.
#
# The IPFS node provides content-addressed archival for sweep bundles
# and replay archives. The HTTP API (port 5001) is used by the Orbital
# SIGINT backend; the gateway (port 8080) is available for browser access.
#
# Usage: bash setup-ipfs.sh
# =============================================================================
set -euo pipefail

IPFS_VERSION="${IPFS_VERSION:-0.27.0}"
IPFS_PATH="${IPFS_PATH:-/mnt/nexus-nas/ipfs}"
IPFS_STORAGE_MAX="${IPFS_STORAGE_MAX:-50GB}"

echo "=== Setting up IPFS (Kubo) on nexus-storage ==="
echo "  Version:     v${IPFS_VERSION}"
echo "  Repo path:   ${IPFS_PATH}"
echo "  Storage max: ${IPFS_STORAGE_MAX}"
echo ""

# ---- Step 1: Install Kubo ----

if command -v ipfs &> /dev/null; then
    echo "[1/5] Kubo already installed: $(ipfs --version)"
else
    echo "[1/5] Installing Kubo v${IPFS_VERSION}..."

    ARCH="$(dpkg --print-architecture)"
    case "$ARCH" in
        arm64|aarch64) ARCH_LABEL="linux-arm64" ;;
        amd64|x86_64)  ARCH_LABEL="linux-amd64" ;;
        *)             echo "ERROR: Unsupported architecture: $ARCH"; exit 1 ;;
    esac

    TARBALL="kubo_v${IPFS_VERSION}_${ARCH_LABEL}.tar.gz"
    wget -q "https://dist.ipfs.tech/kubo/v${IPFS_VERSION}/${TARBALL}" -O /tmp/kubo.tar.gz
    tar xzf /tmp/kubo.tar.gz -C /tmp
    sudo mv /tmp/kubo/ipfs /usr/local/bin/
    rm -rf /tmp/kubo /tmp/kubo.tar.gz

    echo "  Installed: $(ipfs --version)"
fi
echo ""

# ---- Step 2: Initialize IPFS repo ----

export IPFS_PATH

if [ -d "${IPFS_PATH}/config" ] || [ -f "${IPFS_PATH}/config" ]; then
    echo "[2/5] IPFS repo already initialized at ${IPFS_PATH}"
else
    echo "[2/5] Initializing IPFS repo at ${IPFS_PATH}..."
    sudo mkdir -p "${IPFS_PATH}"
    sudo chown "$(whoami):$(id -gn)" "${IPFS_PATH}"

    # Profiles:
    #   flatfs  — simple flat file datastore (good for NFS)
    #   server  — disable local gateway auto-open, optimise for headless
    #   lowpower — reduce CPU/memory for Pi 5
    ipfs init --profile=flatfs,server,lowpower
    echo "  Repo initialized"
fi
echo ""

# ---- Step 3: Configure for cluster use ----

echo "[3/5] Applying configuration..."

# Storage limit
ipfs config Datastore.StorageMax "$IPFS_STORAGE_MAX"

# API on all interfaces (cluster nodes need access)
ipfs config Addresses.API "/ip4/0.0.0.0/tcp/5001"

# Gateway on all interfaces
ipfs config Addresses.Gateway "/ip4/0.0.0.0/tcp/8080"

# Connection manager — conservative for Pi 5
# HighWater: max simultaneous connections before pruning
# LowWater: target connection count after pruning
ipfs config --json Swarm.ConnMgr.HighWater 100
ipfs config --json Swarm.ConnMgr.LowWater 50
ipfs config --json Swarm.ConnMgr.GracePeriod '"30s"'

# Disable mDNS — we use manual peering on VLAN 20
ipfs config --json Discovery.MDNS.Enabled false

# Enable periodic garbage collection (every hour)
ipfs config --json Datastore.GCPeriod '"1h"'

# Reduce DHT server activity (we're mostly a local archive, not a relay)
ipfs config Routing.Type "dhtclient"

# CORS headers for API access from the dashboard
ipfs config --json API.HTTPHeaders.Access-Control-Allow-Origin '["*"]'
ipfs config --json API.HTTPHeaders.Access-Control-Allow-Methods '["PUT","POST","GET"]'

echo "  Configuration applied"
echo ""

# ---- Step 4: Create systemd service ----

echo "[4/5] Creating systemd service..."

sudo tee /etc/systemd/system/ipfs.service > /dev/null << SYSTEMD_EOF
[Unit]
Description=IPFS Kubo Daemon (Orbital SIGINT Archival)
Documentation=https://docs.ipfs.tech
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$(whoami)
Environment=IPFS_PATH=${IPFS_PATH}
ExecStart=/usr/local/bin/ipfs daemon --enable-gc
Restart=on-failure
RestartSec=10
LimitNOFILE=65536

# Resource limits for Pi 5 (4GB RAM model)
MemoryMax=1G
CPUQuota=150%

[Install]
WantedBy=multi-user.target
SYSTEMD_EOF

sudo systemctl daemon-reload
sudo systemctl enable ipfs

echo "  Service created and enabled"
echo ""

# ---- Step 5: Start daemon and verify ----

echo "[5/5] Starting IPFS daemon..."
sudo systemctl start ipfs

# Wait for API to become available
echo -n "  Waiting for API"
for i in $(seq 1 30); do
    if curl -sf http://localhost:5001/api/v0/id > /dev/null 2>&1; then
        echo " ready"
        break
    fi
    echo -n "."
    sleep 1
done
echo ""

# Display node info
PEER_ID=$(ipfs id -f='<id>' 2>/dev/null || echo "unknown")
REPO_SIZE=$(ipfs repo stat 2>/dev/null | grep "RepoSize" | awk '{print $2}' || echo "unknown")

echo ""
echo "=== IPFS Setup Complete ==="
echo ""
echo "  Peer ID:      ${PEER_ID}"
echo "  Repo path:    ${IPFS_PATH}"
echo "  Storage max:  ${IPFS_STORAGE_MAX}"
echo "  Repo size:    ${REPO_SIZE}"
echo ""
echo "  API endpoint: http://10.0.20.11:5001"
echo "  Gateway:      http://10.0.20.11:8080"
echo ""
echo "Verify:"
echo "  curl -s http://10.0.20.11:5001/api/v0/id | python3 -m json.tool"
echo "  curl -s http://10.0.20.11:5001/api/v0/repo/stat | python3 -m json.tool"
echo ""
echo "Backend .env:"
echo "  IPFS_ARCHIVAL_ENABLED=true"
echo "  IPFS_API_URL=http://10.0.20.11:5001"
