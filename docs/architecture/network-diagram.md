# Network Diagram

## Physical Network Topology

```
                          ┌─────────────────────────┐
                          │     INTERNET (WAN)       │
                          └────────────┬────────────┘
                                       │
                          ┌────────────┴────────────┐
                          │   GL.iNet BE9300 Router  │
                          │   Gateway: 10.0.20.1     │
                          │   WireGuard: 10.42.0.x   │
                          │   VLANs: 20, 30          │
                          └──┬──────────────────┬───┘
                             │                  │
              ┌──────────────┴──┐          ┌───┴──────────────┐
              │   VLAN 20       │          │   VLAN 30        │
              │   Pi Cluster    │          │   Workstations   │
              │   10.0.20.0/24  │          │   10.0.30.0/24   │
              └──┬──────────────┘          └───┬──────────────┘
                 │                              │
    ┌────────────┴──────────────────┐    ┌─────┴──────────────┐
    │  TP-Link TL-SG2008P Switch   │    │                     │
    │  8-port Managed PoE+         │    │  ThinkStation P3    │
    │  Ports 1-5: Pi cluster       │    │  10.0.30.3          │
    │  VLAN 20 tagged              │    │  Build/train host   │
    └──┬───┬───┬───┬───┬──────────┘    │                     │
       │   │   │   │   │               │  ThinkPad T14       │
       │   │   │   │   │               │  10.0.30.2          │
       │   │   │   │   │               │  Admin/dev laptop   │
       │   │   │   │   │               └─────────────────────┘
       │   │   │   │   │
       ▼   ▼   ▼   ▼   ▼
```

## Pi 5 Cluster Nodes

```
┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│   nexus-master   │  │    nexus-ai      │  │    nexus-ai2     │
│   10.0.20.3      │  │    10.0.20.4     │  │    10.0.20.6     │
│   WG: 10.42.0.1  │  │    WG: 10.42.0.2 │  │    WG: 10.42.0.3 │
│                  │  │                  │  │                  │
│  ┌─────────────┐ │  │  ┌─────────────┐ │  │  ┌─────────────┐ │
│  │ K3s Server  │ │  │  │ Inference   │ │  │  │ Inference   │ │
│  │ PostgreSQL  │ │  │  │ Hailo-8L    │ │  │  │ (overflow)  │ │
│  │ Redis       │ │  │  │ ML Scoring  │ │  │  │ Ollama      │ │
│  │ Ingestion   │ │  │  └─────────────┘ │  │  └─────────────┘ │
│  └─────────────┘ │  └──────────────────┘  └──────────────────┘
└──────────────────┘

┌──────────────────┐  ┌──────────────────┐
│  nexus-storage   │  │   nexus-admin    │
│  10.0.20.11      │  │   10.0.20.5      │
│  WG: 10.42.0.4   │  │   WG: 10.42.0.5  │
│                  │  │                  │
│  ┌─────────────┐ │  │  ┌─────────────┐ │
│  │ NFS Server  │ │  │  │ FastAPI     │ │
│  │ IQ Archive  │ │  │  │ Frontend    │ │
│  │ Models      │ │  │  │ Sweep Runner│ │
│  │ Replay Data │ │  │  │ Internet GW │ │
│  └─────────────┘ │  │  └─────────────┘ │
└──────────────────┘  └──────────────────┘
```

## WireGuard Mesh Overlay (10.42.0.0/24)

```
            10.42.0.1                10.42.0.2
         nexus-master ◄─────────────► nexus-ai
              ▲ ╲                    ╱ ▲
              │  ╲                  ╱  │
              │   ╲                ╱   │
              │    ╲              ╱    │
              │     ╲            ╱     │
              │      ╲          ╱      │
              │    10.42.0.3   ╱       │
              │    nexus-ai2  ╱        │
              │        ▲     ╱         │
              │        │    ╱          │
              ▼        ▼   ╱           ▼
         nexus-storage ◄──╱───► nexus-admin
            10.42.0.4               10.42.0.5

    Full mesh: every node peers with every other node
    Protocol: WireGuard (Curve25519 + ChaCha20-Poly1305)
    Port: 51820/UDP on all nodes
    Keepalive: 25s
```

## Service Communication Flow

```
                    ┌─────────────┐
                    │   Internet  │
                    └──────┬──────┘
                           │
                           ▼
              ┌────────────────────────┐
              │     nexus-admin        │
              │                        │
   HTTP :80   │  ┌────────┐           │
 ─────────────┼─►│Frontend│           │
              │  │ (nginx)│           │  ┌────────────────┐
              │  └───┬────┘           │  │  External APIs │
              │      │ /api/ proxy    │  │  ACLED, GDELT  │
              │      ▼                │  │  FIRMS, OpenSky│
  HTTP :8768  │  ┌────────┐  fetch   │  │  AIS, NOAA     │
 ─────────────┼─►│  API   │◄─────────┼──│  Safecast      │
              │  │(FastAPI)│          │  └────────────────┘
              │  └───┬────┘          │
              │      │               │
              │  ┌───┴────┐          │
              │  │ Sources│          │
              │  │(Sweep) │          │
              │  └────────┘          │
              └──────┬───────────────┘
                     │
         ┌───────────┼───────────────────┐
         │           │                   │
         ▼           ▼                   ▼
  ┌─────────────┐ ┌──────────┐   ┌────────────┐
  │nexus-master │ │ nexus-ai │   │nexus-store │
  │             │ │          │   │            │
  │ ┌─────────┐│ │┌────────┐│   │ ┌────────┐ │
  │ │Postgres ││ ││Infer-  ││   │ │  NFS   │ │
  │ │ :5432   │◄─┼┤ence   ││   │ │ Server │ │
  │ └─────────┘│ ││ :8501  ││   │ │        │ │
  │ ┌─────────┐│ │└────────┘│   │ │ /raw   │ │
  │ │ Redis   ││ │          │   │ │ /models│ │
  │ │ :6379   ││ └──────────┘   │ │ /replay│ │
  │ └─────────┘│                │ └────────┘ │
  │ ┌─────────┐│                └────────────┘
  │ │Ingest   ││                      ▲
  │ │UDP:5005 ││                      │ NFS mount
  │ └────┬────┘│                      │
  └──────┼─────┘              ┌───────┴───────┐
         │                    │ All nodes     │
         ▼                    │ mount /mnt/nfs│
  ┌─────────────┐             └───────────────┘
  │  Sensors    │
  │             │
  │ ESP32 CSI   │
  │ Flipper Zero│
  │ HackRF One  │
  │ KrakenSDR   │
  └─────────────┘
```

## Port Map

### VLAN 20 — Pi Cluster (10.0.20.0/24)

| Node | Port | Protocol | Service | Access |
|------|------|----------|---------|--------|
| nexus-master | 6443 | TCP | K3s API server | Cluster internal |
| nexus-master | 5432 | TCP | PostgreSQL | ClusterIP + NodePort 30432 |
| nexus-master | 6379 | TCP | Redis | ClusterIP + NodePort 30379 |
| nexus-master | 5005 | UDP | Ingestion (sensor data) | hostNetwork |
| nexus-master | 5006 | TCP | Ingestion (control) | hostNetwork |
| nexus-ai | 8501 | TCP | Inference API | ClusterIP |
| nexus-storage | 2049 | TCP | NFS | LAN |
| nexus-admin | 8768 | TCP | FastAPI | ClusterIP + NodePort 30768 |
| nexus-admin | 80 | TCP | Frontend (nginx) | NodePort 30080 |
| All nodes | 51820 | UDP | WireGuard | Mesh |
| All nodes | 22 | TCP | SSH | Admin |

### VLAN 30 — Workstations (10.0.30.0/24)

| Host | Access | URL |
|------|--------|-----|
| ThinkStation | Dashboard | http://10.0.20.5:30080 |
| ThinkStation | API | http://10.0.20.5:30768 |
| ThinkStation | API Docs | http://10.0.20.5:30768/docs |
| ThinkStation | PostgreSQL | postgresql://orbital:***@10.0.20.3:30432/orbital_sigint |
| ThinkStation | Redis | redis://10.0.20.3:30379 |

## Data Flow

```
Sensors (Sub-GHz, CSI, SDR)
    │
    │ UDP/Serial
    ▼
Ingestion (Rust, nexus-master:5005)
    │
    │ Redis pub/sub
    ▼
API Redis Consumer → PostgreSQL (observations table)
    │
    │ Sweep cycle (every 15 min)
    ▼
Sources (fetch ACLED, GDELT, FIRMS, OpenSky, AIS, etc.)
    │
    │ Batch insert
    ▼
PostgreSQL (observations) ──► Rules Engine ──► Candidate Events
    │                                              │
    │ ML scoring                                   │ Alert classification
    ▼                                              ▼
Inference (ONNX/scikit-learn) ──► Anomaly Scores ──► Dashboard (WebSocket)
    │
    │ Periodic
    ▼
Correlation Engine (HDBSCAN + graph) ──► Multi-source Events
```
