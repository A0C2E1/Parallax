#!/bin/bash
# =============================================================================
# NFS Server Setup — run ON nexus-storage (10.0.20.11)
#
# Creates the shared directory structure and configures NFS exports for
# the Orbital SIGINT cluster. Exports are accessible from both the
# physical VLAN 20 subnet and the WireGuard mesh overlay.
#
# Usage: sudo bash setup-nfs-server.sh
# =============================================================================
set -euo pipefail

echo "=== Setting up NFS Server on nexus-storage ==="

# Install NFS server
sudo apt-get update -qq
sudo apt-get install -y nfs-kernel-server

# Create directory structure for all data categories
sudo mkdir -p /mnt/nexus-nas/orbital-sigint/{raw,models,replay}
sudo mkdir -p /mnt/nexus-nas/orbital-sigint/raw/{hackrf,flipper,csi,kraken}
sudo mkdir -p /mnt/nexus-nas/orbital-sigint/models/{anomaly,classification,csi}
sudo mkdir -p /mnt/nexus-nas/orbital-sigint/replay/{recordings,evaluations}

# Set permissions — accessible by all cluster services
sudo chown -R nobody:nogroup /mnt/nexus-nas/orbital-sigint
sudo chmod -R 775 /mnt/nexus-nas/orbital-sigint

# Configure NFS exports
cat << 'EOF' | sudo tee /etc/exports
# =============================================================================
# Orbital SIGINT NFS Exports
# Accessible by VLAN 20 (10.0.20.0/24) and WireGuard mesh (10.42.0.0/24)
# =============================================================================

# Raw sensor data: IQ recordings, Flipper Sub-GHz, ESP32 CSI
/mnt/nexus-nas/orbital-sigint/raw     10.0.20.0/24(rw,sync,no_subtree_check,no_root_squash) 10.42.0.0/24(rw,sync,no_subtree_check,no_root_squash)

# ML model artifacts: ONNX, Hailo HEF, scikit-learn joblib
/mnt/nexus-nas/orbital-sigint/models  10.0.20.0/24(rw,sync,no_subtree_check,no_root_squash) 10.42.0.0/24(rw,sync,no_subtree_check,no_root_squash)

# Replay and evaluation data
/mnt/nexus-nas/orbital-sigint/replay  10.0.20.0/24(rw,sync,no_subtree_check,no_root_squash) 10.42.0.0/24(rw,sync,no_subtree_check,no_root_squash)
EOF

# Apply exports
sudo exportfs -ra

# Enable and start NFS server
sudo systemctl enable --now nfs-kernel-server

echo ""
echo "NFS exports active:"
sudo exportfs -v

echo ""
echo "Directory structure:"
find /mnt/nexus-nas/orbital-sigint -maxdepth 2 -type d | sort

echo ""
echo "=== NFS Server Ready ==="
echo "Clients can mount with: mount -t nfs 10.0.20.11:/mnt/nexus-nas/orbital-sigint/raw /mnt/nfs/raw"
