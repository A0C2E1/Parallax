# Rollback Guide

Procedures for reverting a failed deployment or recovering from service
degradation on the Orbital SIGINT Pi cluster.

## Automatic Rollback

The CI/CD pipeline (`deploy.yml`) automatically rolls back if the API health
check fails after deployment:

1. Deploy records the current Helm revision before upgrade
2. After `helm upgrade`, the pipeline checks `GET /health` every 10 seconds
3. If health fails for 2 minutes, `helm rollback` restores the previous revision
4. The deployment step exits with failure so the pipeline reports red

**No manual intervention is required** — automatic rollback is the default.

## Manual Rollback

### Quick Rollback (previous revision)

```bash
# One-liner: rollback to the immediately previous version
ssh pi@10.0.20.3 "helm rollback orbital -n orbital-sigint --wait"

# Or using the script (with confirmation prompt)
bash scripts/setup/rollback.sh --prev
```

### Rollback to a Specific Revision

```bash
# Step 1: View history to find the target revision
ssh pi@10.0.20.3 "helm history orbital -n orbital-sigint"

# Step 2: Rollback to that revision
bash scripts/setup/rollback.sh 5
```

The script shows the revision table, prompts for confirmation, performs
the rollback, waits for pods to stabilise, and verifies the API health.

### Emergency Restart (same version, no rollback)

If services are crashing or stuck but you don't want to change the deployed
version:

```bash
# Restart all services (cycles pods without redeploying)
bash scripts/setup/emergency-restart.sh

# Restart only specific services
bash scripts/setup/emergency-restart.sh api
bash scripts/setup/emergency-restart.sh api sources
```

### Nuclear Option (complete redeploy from scratch)

If nothing else works:

```bash
# 1. Uninstall the release
ssh pi@10.0.20.3 "helm uninstall orbital -n orbital-sigint"

# 2. Wait for cleanup
sleep 30

# 3. Full redeploy
bash scripts/setup/deploy-production.sh
```

**Warning:** this causes downtime. Database data is preserved (PostgreSQL
uses a persistent volume on nexus-master), but all running state is lost.

## Rollback Decision Matrix

| Symptom | First Action | If That Fails |
|---------|-------------|---------------|
| API returning 500 errors | `emergency-restart.sh api` | `rollback.sh --prev` |
| Dashboard not loading | Check frontend pod status, restart if CrashLoopBackOff | Rollback |
| Database connection errors | Check PostgreSQL pod, restart if needed | **NOT a rollback case** — check pg config/disk |
| Inference slow/failing | `emergency-restart.sh inference` | Check model files on NFS |
| Sweep runner stuck | `emergency-restart.sh sources` | Check source API credentials |
| Everything broken after deploy | `rollback.sh --prev` | Nuclear option |
| Data corruption | Restore from IPFS archive | **DO NOT rollback** (won't fix data) |
| Node hardware failure | `kubectl cordon <node>` | Redistribute pods manually |
| Redis connection errors | Check Redis pod on nexus-master | Restart Redis, then services |

## What Rollback Does and Does NOT Do

### Does:
- Restores the previous Docker image versions
- Restores the previous Helm values (configuration)
- Restarts all pods with the previous container images

### Does NOT:
- Roll back database migrations (Alembic is forward-only)
- Restore deleted data
- Fix infrastructure issues (disk full, network down, node failure)
- Undo manual configuration changes made via SSH

## Post-Rollback Checklist

After any rollback, verify:

1. **Health check passes:**
   ```bash
   curl -sf http://10.0.20.5:30768/health | python3 -m json.tool
   ```

2. **All pods running:**
   ```bash
   ssh pi@10.0.20.3 "kubectl -n orbital-sigint get pods"
   ```

3. **Sweep runner active** (should see a new sweep within 15 minutes):
   ```bash
   curl -sf http://10.0.20.5:30768/api/v1/sweeps?limit=1 | python3 -m json.tool
   ```

4. **Dashboard accessible:**
   Open http://10.0.20.5:30080 in a browser

5. **Run smoke test:**
   ```bash
   bash scripts/setup/smoke-test.sh
   ```

## Helm Revision History

Every deployment creates a new Helm revision. View the history:

```bash
ssh pi@10.0.20.3 "helm history orbital -n orbital-sigint"
```

Output:
```
REVISION  UPDATED                   STATUS      DESCRIPTION
1         2024-06-01 10:00:00       deployed    Install complete
2         2024-06-15 14:30:00       superseded  Upgrade complete
3         2024-06-20 09:00:00       deployed    Upgrade complete
```

- `deployed` = currently running
- `superseded` = replaced by a newer revision
- `failed` = upgrade attempt that failed
- `rolled_back` = created by a rollback operation

## Related Scripts

| Script | Purpose |
|--------|---------|
| `scripts/setup/rollback.sh` | Interactive Helm rollback with history + verification |
| `scripts/setup/emergency-restart.sh` | Restart pods without changing the deployed version |
| `scripts/setup/deploy-production.sh` | Full production deployment from scratch |
| `scripts/setup/smoke-test.sh` | Quick API health check |
| `scripts/setup/verify-deployment.sh` | Full cluster verification (SSH-based) |
