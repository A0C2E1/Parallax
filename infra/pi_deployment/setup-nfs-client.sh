#!/bin/bash
# =============================================================================
# NFS Client Setup — run on each CLIENT node
# (nexus-master, nexus-ai, nexus-ai2, nexus-admin)
#
# Mounts the shared NFS exports from nexus-storage and adds them to fstab
# for persistence across reboots.
#
# Usage: bash setup-nfs-client.sh [nfs_server_ip]
# =============================================================================
set -euo pipefail

NFS_SERVER="${1:-10.0.20.11}"
echo "=== Setting up NFS Client (server: $NFS_SERVER) ==="

# Install NFS client utilities
sudo apt-get update -qq
sudo apt-get install -y nfs-common

# Create mount points
sudo mkdir -p /mnt/nfs/{raw,models,replay}

# Add entries to fstab (idempotent — skips if already present)
declare -A MOUNTS
MOUNTS[raw]="/mnt/nfs/raw"
MOUNTS[models]="/mnt/nfs/models"
MOUNTS[replay]="/mnt/nfs/replay"

for mount_name in "${!MOUNTS[@]}"; do
    mount_point="${MOUNTS[$mount_name]}"
    nfs_path="${NFS_SERVER}:/mnt/nexus-nas/orbital-sigint/${mount_name}"
    fstab_entry="${nfs_path} ${mount_point} nfs4 defaults,_netdev,soft,timeo=150,retrans=3 0 0"

    if grep -q "${mount_point}" /etc/fstab; then
        echo "  [exists] ${mount_name} already in fstab"
    else
        echo "$fstab_entry" | sudo tee -a /etc/fstab > /dev/null
        echo "  [added]  ${mount_name} → ${mount_point}"
    fi
done

# Mount all NFS filesystems
sudo mount -a

echo ""
echo "NFS Mounts:"
df -h | grep nfs || echo "  (no NFS mounts visible — server may be unreachable)"

echo ""
echo "=== NFS Client Ready ==="
