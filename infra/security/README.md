# TLS Certificate Management

Internal TLS for the Orbital SIGINT cluster using a self-signed Certificate
Authority.  All inter-service communication (API, PostgreSQL, Redis, IPFS,
inference) can be encrypted with these certificates.

## Certificate Inventory

| Certificate | Node(s) | SANs | Lifetime |
|-------------|---------|------|----------|
| `ca.crt` | All nodes | — | 10 years |
| `api.crt` | nexus-admin | 10.0.20.5, nexus-admin, localhost | 1 year |
| `postgres.crt` | nexus-master | 10.0.20.3, nexus-master, localhost | 1 year |
| `redis.crt` | nexus-master | 10.0.20.3, nexus-master, localhost | 1 year |
| `inference.crt` | nexus-ai | 10.0.20.4, nexus-ai, localhost | 1 year |
| `ipfs.crt` | nexus-storage | 10.0.20.11, nexus-storage, localhost | 1 year |

## Generate

```bash
bash infra/security/generate-certs.sh
```

Creates the CA (once) and all service certificates.  Re-running regenerates
service certs without touching the CA.

## Deploy

```bash
SSH_USER=pi bash infra/security/deploy-certs.sh
```

Copies certificates to `/etc/orbital-sigint/certs/` on each node.  Keys are
set to mode 600 (owner-read only).

## Rotation

Service certificates expire after **1 year**.  To rotate:

1. Re-run `generate-certs.sh` (reuses existing CA, issues new service certs)
2. Re-run `deploy-certs.sh`
3. Restart services:
   ```bash
   kubectl -n orbital-sigint rollout restart deploy --all
   ```

## Service Configuration

Services reference certificates via environment variables:

```env
TLS_CERT_PATH=/etc/orbital-sigint/certs/<service>.crt
TLS_KEY_PATH=/etc/orbital-sigint/certs/<service>.key
TLS_CA_PATH=/etc/orbital-sigint/certs/ca.crt
```

### PostgreSQL (`postgresql.conf`)

```ini
ssl = on
ssl_cert_file = '/etc/orbital-sigint/certs/postgres.crt'
ssl_key_file = '/etc/orbital-sigint/certs/postgres.key'
ssl_ca_file = '/etc/orbital-sigint/certs/ca.crt'
```

### Redis (`redis.conf`)

```ini
tls-port 6380
tls-cert-file /etc/orbital-sigint/certs/redis.crt
tls-key-file /etc/orbital-sigint/certs/redis.key
tls-ca-cert-file /etc/orbital-sigint/certs/ca.crt
```

### FastAPI (uvicorn)

```bash
uvicorn services.api.main:app \
    --ssl-keyfile /etc/orbital-sigint/certs/api.key \
    --ssl-certfile /etc/orbital-sigint/certs/api.crt
```

### Python clients (httpx)

```python
import httpx
client = httpx.AsyncClient(verify="/etc/orbital-sigint/certs/ca.crt")
```

## Security Notes

- **Private keys** (`*.key`) are in `.gitignore` and must never be committed
- The CA key (`ca.key`) is the root of trust — protect it carefully
- If the CA key is compromised, regenerate everything from scratch
- All certificates use SHA-256 signatures
- Service keys are 2048-bit RSA (sufficient for internal use, fast on Pi 5)
- CA key is 4096-bit RSA for longer-term security

## File Layout

```
infra/security/
├── README.md
├── generate-certs.sh
├── deploy-certs.sh
└── certs/
    ├── .gitkeep
    ├── ca.crt          (CA certificate — distribute to all nodes)
    ├── ca.key          (CA private key — PROTECT THIS)
    ├── api.crt         (FastAPI service certificate)
    ├── api.key         (FastAPI private key)
    ├── postgres.crt
    ├── postgres.key
    ├── redis.crt
    ├── redis.key
    ├── inference.crt
    ├── inference.key
    ├── ipfs.crt
    └── ipfs.key
```
