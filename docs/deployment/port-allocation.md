# Orbital SIGINT Port Allocation

Audited 2026-04-16 against live cluster state. See `cluster-audit.md` for raw data.

## Cluster Context

The Pi cluster runs existing workloads across 5 nodes:

| Port Range | Existing Service | Nodes |
|------------|-----------------|-------|
| 22 | SSH | all |
| 53 | dnsmasq | master, ai, storage, admin |
| 2049 | NFS | storage |
| 4001, 5001, 8080 | IPFS | master, ai, storage, admin |
| 5353 | mDNS (avahi + IPFS) | all |
| 6443-6444 | K3s API server | master (server), workers (proxy) |
| 8090 | llama-server | ai |
| 8545-8546, 8551 | Geth RPC/WS/authrpc | master, ai, storage |
| 8765, 8766, 8768 | Python services (agents) | admin |
| 8880 | Python service | admin |
| 10250 | kubelet | all K3s nodes |
| 11434 | Ollama | master |
| 30303 | Geth P2P | master, ai, storage |
| 51820 | WireGuard | master, ai, storage, admin |

No existing NodePort services, Helm releases, or PersistentVolumes.
No ingress controller deployed.
NFS export: `/mnt/nexus-nas` on nexus-storage (serves VLAN 10 + 20).

## Orbital SIGINT Port Choices

| Service | Type | Port | Node | Rationale |
|---------|------|------|------|-----------|
| Dashboard | NodePort | **30180** | nexus-admin | Moved from 30080; 30100-30200 range avoids common defaults |
| API | NodePort | **30188** | nexus-admin | New; mnemonic for 8768→88; same safe range |
| PostgreSQL | ClusterIP | 5432 | nexus-master | Internal only, namespace-isolated; no existing PG on cluster |
| Redis | ClusterIP | 6379 | nexus-master | Internal only, namespace-isolated; no existing Redis on cluster |
| Inference | ClusterIP | 8501 | nexus-ai | Internal only; no conflict (ai uses 8090 for llama-server) |
| Ingestion UDP | hostPort | 5005 | nexus-master | Required for raw sensor UDP; no conflict on master |
| Ingestion TCP | hostPort | 5006 | nexus-master | Health/control plane; no conflict on master |

## Conflict Awareness

- **Port 8768 (API container port):** nexus-admin host already binds 8768 (Discord agent hierarchy manager). No conflict because the API runs inside a pod with container networking, but avoid `hostNetwork: true` on this service.
- **Port 8080 (IPFS gateway):** IPFS binds 8080 on master/ai/storage/admin. Orbital SIGINT does not use 8080.
- **Port 8545-8546 (Geth):** Bound on master/ai/storage. Orbital SIGINT does not use these.
- **Port 11434 (Ollama):** Bound on master. Orbital SIGINT inference uses 8501 — no conflict.

## Resource Budget

Reduced from original values to be a good neighbor on a shared cluster:

| Service | CPU Request | CPU Limit | Mem Request | Mem Limit |
|---------|-------------|-----------|-------------|-----------|
| PostgreSQL | 250m | 1500m | 512Mi | 1.5Gi |
| Redis | 100m | 500m | 128Mi | 512Mi |
| API | 200m | 1000m | 256Mi | 768Mi |
| Sources | 200m | 1000m | 256Mi | 512Mi |
| Inference | 500m | 2000m | 512Mi | 2Gi |
| Ingestion | 200m | 1000m | 128Mi | 256Mi |
| Frontend | 50m | 250m | 64Mi | 128Mi |
| **Total** | **1500m** | **7250m** | **1856Mi** | **5.6Gi** |
