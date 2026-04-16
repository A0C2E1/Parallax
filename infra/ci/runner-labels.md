# Self-Hosted Runner Configuration

## Runner Details

| Field | Value |
|-------|-------|
| **Name** | `thinkstation-orbital` |
| **Host** | ThinkStation P520 (10.0.30.3) |
| **OS** | Ubuntu 22.04 LTS |
| **Arch** | x86_64 |
| **Service** | `actions.runner.*.thinkstation-orbital.service` |
| **Work dir** | `~/actions-runner/_work` |

## Labels

| Label | Purpose |
|-------|---------|
| `self-hosted` | Standard indicator — distinguishes from GitHub-hosted runners |
| `orbital-sigint` | Project-specific — prevents cross-project job scheduling |
| `linux` | OS label |
| `x64` | Architecture label |

## Usage in Workflows

### Jobs that need cluster access (deploy, smoke test)

```yaml
jobs:
  deploy:
    runs-on: [self-hosted, orbital-sigint]
    steps:
      - name: Deploy via Helm
        run: ssh pi@10.0.20.3 "helm upgrade ..."
```

The `self-hosted` + `orbital-sigint` label combination ensures the job runs
on the ThinkStation and not on any other self-hosted runner.

### Standard CI jobs (lint, test, build)

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
```

These use GitHub-hosted runners — no SSH to the cluster, no self-hosted
runner needed.

## Which Workflows Use the Self-Hosted Runner

| Workflow | Jobs on self-hosted | Reason |
|----------|-------------------|--------|
| `deploy.yml` | pre-check, deploy, summary | SSH to cluster for Helm + kubectl |
| `ci.yaml` | none | All CI runs on GitHub-hosted |
| `integration.yml` | none | Uses service containers on GitHub-hosted |
| `build-images.yml` | none | Docker builds on GitHub-hosted |

## Requirements on the ThinkStation

The runner environment must have:

- **SSH key access** to all Pi nodes (`ssh pi@10.0.20.{3,4,5,6,11}`)
- **Docker** with Buildx (for multi-arch image builds)
- **Helm 3** (for chart linting, templating, and deploy)
- **rsync** (for syncing charts to nexus-master)
- **Python 3.11+** (for running smoke tests and scripts)
- **Node.js 20+** (optional, for frontend builds)
- **jq** (for parsing JSON in deploy scripts)
- **curl** (for health checks)

## Management

```bash
# Check status
sudo ~/actions-runner/svc.sh status

# View logs
journalctl -u actions.runner.*.thinkstation-orbital.service -f

# Stop/start
sudo ~/actions-runner/svc.sh stop
sudo ~/actions-runner/svc.sh start

# Update runner (re-run setup)
bash infra/ci/setup-runner.sh https://github.com/<OWNER>/orbital-sigint

# Remove runner
cd ~/actions-runner
sudo ./svc.sh stop
sudo ./svc.sh uninstall
./config.sh remove --token <TOKEN>
```

## Security Considerations

- The runner has SSH access to all cluster nodes — treat the ThinkStation
  as a privileged machine
- Runner tokens are scoped to the repository, not the organisation
- The `_work` directory may contain checked-out code and secrets during
  workflow execution — it is cleaned between runs
- Consider restricting which workflows can use self-hosted runners via
  GitHub's runner group permissions
