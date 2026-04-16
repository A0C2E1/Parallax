# Operations Runbook

## Daily Operations

### Check System Health
```bash
# Quick smoke test (HTTP only, no SSH)
./scripts/setup/smoke-test.sh

# Full verification (requires SSH to cluster)
./scripts/setup/verify-deployment.sh

# Or via dashboard: http://10.0.20.5:30080 → Node Health panel
```

### View Logs
```bash
# API logs
kubectl -n orbital-sigint logs deploy/api -f

# Sweep runner logs (shows ingestion cycle)
kubectl -n orbital-sigint logs deploy/sources -f

# Inference logs
kubectl -n orbital-sigint logs deploy/inference -f

# Ingestion (Rust) logs
kubectl -n orbital-sigint logs deploy/ingestion -f

# All pods with timestamps
kubectl -n orbital-sigint logs -l app.kubernetes.io/name=orbital-sigint \
  -f --max-log-requests=10 --timestamps
```

### Monitor Sweeps
```bash
# Last 5 sweeps
curl -s http://10.0.20.5:30768/api/v1/sweeps?limit=5 | python3 -m json.tool

# Trigger manual sweep
curl -X POST http://10.0.20.5:30768/api/v1/sweeps/trigger

# Check sweep delta (what changed since last sweep)
curl -s http://10.0.20.5:30768/api/v1/rules/delta/latest | python3 -m json.tool
```

### Monitor Cluster Health
```bash
# Full cluster status from the health monitor
curl -s http://10.0.20.5:30768/api/v1/health/cluster | python3 -m json.tool

# Per-component health
curl -s http://10.0.20.5:30768/api/v1/health/db | python3 -m json.tool
curl -s http://10.0.20.5:30768/api/v1/health/redis | python3 -m json.tool

# Pipeline latency (sensor → dashboard)
curl -s http://10.0.20.5:30768/api/v1/health/latency | python3 -m json.tool
```

---

## Common Tasks

### Restart a Service
```bash
kubectl -n orbital-sigint rollout restart deploy/<service>
# service: api, sources, inference, ingestion, frontend, postgres, redis
```

### Scale a Service
```bash
kubectl -n orbital-sigint scale deploy/api --replicas=2
```

### Update Configuration
```bash
# Edit values
vim infra/helm/orbital-sigint/values-production.yaml

# Apply via Helm upgrade
ssh pi@10.0.20.3 "helm upgrade orbital /tmp/helm-orbital/ \
  -n orbital-sigint \
  -f /tmp/helm-orbital/values.yaml \
  -f /tmp/helm-orbital/values-production.yaml \
  -f /tmp/helm-orbital/values-secrets.yaml"

# Or redeploy from ThinkStation
SKIP_BUILD=1 bash scripts/setup/deploy-production.sh
```

### Deploy New Model Version
```bash
# 1. Train on ThinkStation
python scripts/training/train_anomaly_models.py --export-onnx --version v0.2

# 2. Sync to NFS
rsync -avz models/ pi@10.0.20.11:/mnt/nexus-nas/orbital-sigint/models/

# 3. Update inference service config
kubectl -n orbital-sigint set env deploy/inference MODEL_VERSION=v0.2

# 4. Restart inference to pick up new models
kubectl -n orbital-sigint rollout restart deploy/inference

# 5. Verify
curl -s http://10.0.20.4:8501/health | python3 -m json.tool
```

### Run Evaluation
```bash
python scripts/evaluation/run_evaluation.py \
  --start 2024-01-01 --end 2024-06-01 \
  --output-dir docs/evaluation
```

### Replay IQ Recording
```bash
# List available recordings
python scripts/evaluation/replay_iq.py --list

# Replay and analyze
python scripts/evaluation/replay_iq.py \
  --recording /mnt/nfs/raw/hackrf/hackrf_434MHz_20240601_120000 \
  --speed 0 --verify-annotations
```

### Import New Historical Data
```bash
python scripts/import/import_historical.py \
  --file data/reference/new_dataset.csv \
  --format generic_csv \
  --provenance new_dataset_2024

python scripts/import/compute_iss_geometry.py --fetch-tle
```

### Run Database Migrations
```bash
# From ThinkStation (via kubectl exec)
ssh pi@10.0.20.3 "kubectl -n orbital-sigint exec deploy/api -- \
  python -m alembic upgrade head"

# Or via Helm (migrations run as pre-install/pre-upgrade hook)
```

---

## Troubleshooting

### Pod CrashLoopBackOff
```bash
# Check pod events
kubectl -n orbital-sigint describe pod <pod-name>

# Check logs from previous crashed instance
kubectl -n orbital-sigint logs <pod-name> --previous

# Common causes:
#   - Missing secrets (check orbital-secrets)
#   - Database not ready (postgres pod not running)
#   - NFS not mounted (nfs-common not installed, server down)
#   - Image not found (check k3s ctr images ls)
```

### Database Connection Refused
```bash
# Check postgres pod
kubectl -n orbital-sigint get pods -l app=postgres

# Check postgres logs
kubectl -n orbital-sigint logs deploy/postgres

# Direct test from master
ssh pi@10.0.20.3 'kubectl -n orbital-sigint exec deploy/postgres -- \
  psql -U orbital -d orbital_sigint -c "SELECT 1"'

# Check if secret has correct password
kubectl -n orbital-sigint get secret orbital-secrets -o jsonpath='{.data.POSTGRES_PASSWORD}' | base64 -d
```

### NFS Mount Stale
```bash
# On affected node — force unmount and remount
sudo umount -l /mnt/nfs/raw
sudo mount -a

# Check NFS server is exporting
ssh pi@10.0.20.11 'sudo exportfs -v'

# Check NFS server process
ssh pi@10.0.20.11 'sudo systemctl status nfs-kernel-server'
```

### High Memory Usage
```bash
# Per-pod resource usage
kubectl -n orbital-sigint top pods

# Per-node resource usage
kubectl top nodes

# Check if OOM killed
kubectl -n orbital-sigint get events --sort-by=.lastTimestamp | grep -i oom
```

### Sweep Runner Not Fetching Data
```bash
# Check sweep runner logs
kubectl -n orbital-sigint logs deploy/sources --tail=50

# Verify API keys are set
kubectl -n orbital-sigint exec deploy/sources -- env | grep -E "ACLED|FIRMS|AISSTREAM"

# Check last sweep result
curl -s 'http://10.0.20.5:30768/api/v1/sweeps?limit=1' | python3 -m json.tool

# Common causes:
#   - API key expired or rate-limited
#   - No internet access (nexus-admin is the only gateway node)
#   - DNS resolution failure
```

### Inference Service Slow or Unresponsive
```bash
# Check inference logs
kubectl -n orbital-sigint logs deploy/inference --tail=20

# Check model files on NFS
ssh pi@10.0.20.11 'ls -la /mnt/nexus-nas/orbital-sigint/models/'

# Check NFS mount on AI node
ssh pi@10.0.20.4 'ls -la /app/models/ 2>/dev/null || echo "models not mounted"'

# Test inference directly
curl -s http://10.0.20.4:8501/health | python3 -m json.tool
```

### WireGuard Mesh Degraded
```bash
# Check WireGuard on all nodes
for ip in 10.0.20.3 10.0.20.4 10.0.20.6 10.0.20.11 10.0.20.5; do
  echo -n "$ip: "
  ssh pi@$ip 'sudo wg show wg0 2>/dev/null | grep -c "latest handshake"' 2>/dev/null || echo "unreachable"
done

# Restart WireGuard on a specific node
ssh pi@10.0.20.3 'sudo systemctl restart wg-quick@wg0'

# Regenerate configs if keys changed
bash infra/wireguard/generate-configs.sh
bash infra/wireguard/deploy-wireguard.sh
```

### Image Not Found (ErrImagePull)
```bash
# Check what images are available on the node
ssh pi@10.0.20.5 'sudo k3s ctr images ls | grep orbital'

# Re-import an image
scp /tmp/orbital-api.tar.gz pi@10.0.20.5:/tmp/
ssh pi@10.0.20.5 'gunzip /tmp/orbital-api.tar.gz && sudo k3s ctr images import /tmp/orbital-api.tar'
```

---

## Backup Procedures

### Database Backup
```bash
# Full database dump (compressed)
ssh pi@10.0.20.3 'kubectl -n orbital-sigint exec deploy/postgres -- \
  pg_dump -U orbital orbital_sigint | gzip > /tmp/db_backup.sql.gz'
scp pi@10.0.20.3:/tmp/db_backup.sql.gz \
  /mnt/nexus-nas/orbital-sigint/raw/backups/db_$(date +%Y%m%d).sql.gz

# Restore from backup
gunzip -c backup.sql.gz | kubectl -n orbital-sigint exec -i deploy/postgres -- \
  psql -U orbital -d orbital_sigint
```

### Model Backup
```bash
# Models are on NFS — verify they exist
ssh pi@10.0.20.11 'ls -la /mnt/nexus-nas/orbital-sigint/models/'

# Archive to external storage
ssh pi@10.0.20.11 'tar czf /tmp/models_backup.tar.gz \
  /mnt/nexus-nas/orbital-sigint/models/'
```

### IQ Recording Archive
```bash
# SigMF recordings are already on NFS
ssh pi@10.0.20.11 'du -sh /mnt/nexus-nas/orbital-sigint/raw/hackrf/'
```

---

## Performance Tuning

### PostgreSQL
```bash
# Check current settings
kubectl -n orbital-sigint exec deploy/postgres -- \
  psql -U orbital -c "SHOW shared_buffers; SHOW work_mem; SHOW effective_cache_size;"

# For Pi 5 (8GB RAM), recommended settings:
#   shared_buffers = 512MB
#   work_mem = 16MB
#   effective_cache_size = 4GB
#   maintenance_work_mem = 256MB
```

### Sweep Interval
```bash
# Reduce for more frequent data collection (increases API usage)
kubectl -n orbital-sigint set env deploy/sources SWEEP_INTERVAL_SECONDS=300

# Increase for lower resource usage
kubectl -n orbital-sigint set env deploy/sources SWEEP_INTERVAL_SECONDS=1800
```

### Inference Latency
```bash
# Check current inference timing
curl -s http://10.0.20.4:8501/health | python3 -m json.tool

# If slow:
#   1. Use lighter model (scikit-learn instead of ONNX for simple scoring)
#   2. Reduce batch size
#   3. Enable Hailo-8L acceleration (mount HailoRT runtime into container)
```

### Redis Memory
```bash
# Check Redis memory usage
kubectl -n orbital-sigint exec deploy/redis -- redis-cli info memory | grep used_memory_human

# Adjust max memory in Helm values: redis.maxMemory
```

---

## Scheduled Maintenance

### Weekly
- Review sweep logs for persistent source failures
- Check disk usage on nexus-storage NFS exports
- Verify all WireGuard peers have recent handshakes

### Monthly
- Database VACUUM ANALYZE
  ```bash
  kubectl -n orbital-sigint exec deploy/postgres -- \
    psql -U orbital -d orbital_sigint -c "VACUUM ANALYZE;"
  ```
- Review and rotate old IQ recordings
- Update API keys if approaching expiration
- Check for Pi OS security updates

### Quarterly
- Retrain anomaly detection models with accumulated data
- Re-run evaluation suite against updated models
- Review and tune rule engine thresholds
- Update Docker base images for security patches
