# Deployment Guide

## Prerequisites

### Hardware
- 5x Raspberry Pi 5 (8GB RAM, 256GB NVMe each)
- GL.iNet BE9300 router with VLAN configuration
- TP-Link TL-SG2008P managed PoE switch
- ThinkStation P3 Ultra as build/train workstation
- Hailo-8L M.2 accelerator on nexus-ai

### Software on Pi Nodes
- Raspberry Pi OS 64-bit (Bookworm Lite)
- K3s (auto-installed by bootstrap script)
- WireGuard (auto-installed)
- NFS client (auto-installed)

### Software on ThinkStation
- Docker with buildx for multi-arch builds
- kubectl configured to reach K3s
- Helm 3
- SSH key access to all Pi nodes
- Python 3.11+ with project dependencies

## Deployment Steps

### 1. Bootstrap the Cluster (One-time)

```bash
# From the ThinkStation — sets up K3s, WireGuard, NFS on all nodes
bash infra/pi_deployment/bootstrap-all.sh
```

This runs in sequence:
1. NFS server on nexus-storage
2. K3s server on nexus-master (retrieves join token)
3. K3s agents on nexus-ai, nexus-ai2, nexus-admin
4. WireGuard full mesh VPN
5. Cluster verification

### 2. Configure Secrets

```bash
cd infra/helm/orbital-sigint/
cp values-secrets.yaml.example values-secrets.yaml
# Edit values-secrets.yaml with real API keys and passwords
```

Required secrets:
| Secret | Source | Required |
|--------|--------|----------|
| `postgresPassword` | Generate a strong password | Yes |
| `acledApiKey` | https://acleddata.com/acleddatanew/wp-content/uploads/2021/11/ACLED_Access-Guide_October-2021.pdf | Yes |
| `acledEmail` | Your registration email | Yes |
| `firmsMapKey` | https://firms.modaps.eosdis.nasa.gov/api/area/ | Yes |
| `aistreamApiKey` | https://aisstream.io/ | Optional |
| `openSkyUsername` | https://opensky-network.org/ | Optional |

### 3. Deploy

```bash
# Full deployment: build images, transfer, deploy Helm chart
bash scripts/setup/deploy-production.sh

# With custom values:
bash scripts/setup/deploy-production.sh values-production.yaml values-secrets.yaml

# Skip Docker builds (reuse existing images):
SKIP_BUILD=1 bash scripts/setup/deploy-production.sh
```

### 4. Import Historical Data

```bash
bash scripts/import/run_initial_import.sh
```

### 5. Train Models

```bash
# Train on ThinkStation, export to ONNX
python scripts/training/train_anomaly_models.py --export-onnx

# Sync models to NFS for cluster access
rsync -avz models/ pi@10.0.20.11:/mnt/nexus-nas/orbital-sigint/models/
```

### 6. Verify

```bash
# API health
curl http://10.0.20.5:30768/health

# Dashboard
open http://10.0.20.5:30080

# Trigger first sweep manually
curl -X POST http://10.0.20.5:30768/api/v1/sweeps/trigger
```

## Network Topology

```
ThinkStation (10.0.30.3) ─── VLAN 30 ───┐
ThinkPad (10.0.30.2) ──── VLAN 30 ──────┤
                                          │
                               GL.iNet BE9300 Router
                                          │
Pi Cluster ──────────── VLAN 20 ──────────┘
  nexus-master  (10.0.20.3)  [K3s server, PostgreSQL, Redis, Ingestion]
  nexus-ai      (10.0.20.4)  [Inference, Hailo-8L]
  nexus-ai2     (10.0.20.6)  [Inference overflow, Ollama]
  nexus-storage (10.0.20.11) [NFS server, IQ archive]
  nexus-admin   (10.0.20.5)  [API, Sources, Frontend, Internet gateway]

WireGuard overlay: 10.42.0.0/24 (full mesh between all nodes)
```

## Service Endpoints

| Service | Cluster URL | External URL | Purpose |
|---------|------------|--------------|---------|
| Dashboard | http://frontend:80 | http://10.0.20.5:30080 | Web UI |
| API | http://api-service:8768 | http://10.0.20.5:30768 | REST API |
| API Docs | — | http://10.0.20.5:30768/docs | Swagger UI |
| PostgreSQL | postgres:5432 | 10.0.20.3:30432 | Database |
| Redis | redis:6379 | 10.0.20.3:30379 | Cache/queue |
| Inference | http://inference:8501 | — | ML scoring (internal) |
| Ingestion | UDP 10.0.20.3:5005 | — | Sensor data (hostNetwork) |

## Updating the Deployment

### Code Changes (no infra change)
```bash
# Rebuild and redeploy
bash scripts/setup/deploy-production.sh
```

### Configuration Changes
```bash
# Edit values, redeploy Helm only
SKIP_BUILD=1 bash scripts/setup/deploy-production.sh
```

### Model Updates
```bash
# Train new models, sync to NFS, restart inference
rsync -avz models/ pi@10.0.20.11:/mnt/nexus-nas/orbital-sigint/models/
ssh pi@10.0.20.3 "kubectl -n orbital-sigint rollout restart deployment/inference"
```

### Rolling Back
```bash
ssh pi@10.0.20.3 "helm -n orbital-sigint rollback orbital"
```

## Troubleshooting

### Pod won't start
```bash
kubectl -n orbital-sigint describe pod <pod-name>
kubectl -n orbital-sigint logs <pod-name>
kubectl -n orbital-sigint get events --sort-by=.lastTimestamp
```

### Database connection issues
```bash
# Check postgres pod
kubectl -n orbital-sigint logs deploy/postgres
# Test connectivity from API pod
kubectl -n orbital-sigint exec deploy/api -- python -c "
from sqlalchemy import text, create_engine
import os
e = create_engine(os.environ['DATABASE_URL'].replace('+asyncpg', ''))
with e.connect() as c: print(c.execute(text('SELECT 1')).scalar())
"
```

### NFS mount failure
```bash
# On client node: check mounts
mount | grep nfs
# On nexus-storage: check exports
sudo exportfs -v
# Test mount manually
sudo mount -t nfs4 10.0.20.11:/mnt/nexus-nas/orbital-sigint/raw /mnt/nfs/raw
```

### Image not found (ErrImagePull)
```bash
# Import image manually on the target node
ssh pi@<node-ip> "sudo k3s ctr images ls | grep orbital"
# Re-import if missing
scp /tmp/orbital-<service>.tar.gz pi@<node-ip>:/tmp/
ssh pi@<node-ip> "gunzip /tmp/orbital-<service>.tar.gz && sudo k3s ctr images import /tmp/orbital-<service>.tar"
```

### WireGuard mesh issues
```bash
# Check status on any node
ssh pi@10.0.20.3 "sudo wg show wg0"
# Restart WireGuard
ssh pi@10.0.20.3 "sudo systemctl restart wg-quick@wg0"
# Verify peer handshakes
ssh pi@10.0.20.3 "sudo wg show wg0 | grep 'latest handshake'"
```

### Sweep runner not producing data
```bash
# Check logs
kubectl -n orbital-sigint logs deploy/sources -f
# Verify API keys are set
kubectl -n orbital-sigint exec deploy/sources -- env | grep -E "ACLED|FIRMS"
# Trigger manual sweep
curl -X POST http://10.0.20.5:30768/api/v1/sweeps/trigger
```
