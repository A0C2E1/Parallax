#!/bin/bash
# =============================================================================
# GitHub Actions Self-Hosted Runner — ThinkStation Setup
#
# Installs and configures a GitHub Actions runner on the ThinkStation
# (10.0.30.3) so CI/CD workflows can deploy directly to the Pi cluster
# via SSH.
#
# The runner runs as a systemd service and automatically reconnects
# after reboots.
#
# Prerequisites:
#   - Docker installed and running
#   - Helm 3 installed
#   - SSH key access to all Pi nodes (pi@10.0.20.x)
#   - A GitHub registration token (from repo Settings → Actions → Runners)
#
# Usage:
#   bash infra/ci/setup-runner.sh https://github.com/<OWNER>/orbital-sigint
#
# To uninstall:
#   cd ~/actions-runner && sudo ./svc.sh stop && sudo ./svc.sh uninstall
#   ./config.sh remove --token <TOKEN>
# =============================================================================
set -euo pipefail

REPO_URL="${1:-}"
RUNNER_DIR="${RUNNER_DIR:-${HOME}/actions-runner}"
RUNNER_NAME="thinkstation-orbital"
RUNNER_LABELS="self-hosted,orbital-sigint,linux,x64"

if [ -z "$REPO_URL" ]; then
    echo "Usage: $0 <github-repo-url>"
    echo "  Example: $0 https://github.com/myorg/orbital-sigint"
    exit 1
fi

echo "============================================================"
echo "  GitHub Actions — Self-Hosted Runner Setup"
echo "============================================================"
echo ""
echo "  Repository:  ${REPO_URL}"
echo "  Runner name: ${RUNNER_NAME}"
echo "  Labels:      ${RUNNER_LABELS}"
echo "  Install dir: ${RUNNER_DIR}"
echo ""


# ---------------------------------------------------------------------------
# [1] Prerequisites
# ---------------------------------------------------------------------------

echo "[1/5] Checking prerequisites..."

PREREQ_OK=true

check_prereq() {
    local name="$1"
    local cmd="$2"
    if eval "$cmd" > /dev/null 2>&1; then
        echo "  [OK]   ${name}"
    else
        echo "  [FAIL] ${name}"
        PREREQ_OK=false
    fi
}

check_prereq "Docker"    "command -v docker && docker info"
check_prereq "Helm 3"    "command -v helm && helm version"
check_prereq "SSH to nexus-master (10.0.20.3)" \
    "ssh -o ConnectTimeout=5 -o BatchMode=yes pi@10.0.20.3 'echo ok'"
check_prereq "SSH to nexus-admin (10.0.20.5)" \
    "ssh -o ConnectTimeout=5 -o BatchMode=yes pi@10.0.20.5 'echo ok'"
check_prereq "K3s accessible via SSH" \
    "ssh pi@10.0.20.3 'kubectl get nodes --no-headers' 2>/dev/null | grep -q Ready"
check_prereq "Python 3.11+" \
    "python3 --version 2>/dev/null | grep -qE '3\.(1[1-9]|[2-9][0-9])'"
check_prereq "rsync" \
    "command -v rsync"

echo ""
if [ "$PREREQ_OK" != "true" ]; then
    echo "Some prerequisites are missing. Install them before continuing."
    echo ""
    echo "Quick install guide:"
    echo "  Docker:  curl -fsSL https://get.docker.com | sh"
    echo "  Helm:    curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash"
    echo "  SSH key: ssh-keygen -t ed25519 && ssh-copy-id pi@10.0.20.3"
    exit 1
fi


# ---------------------------------------------------------------------------
# [2] Download runner
# ---------------------------------------------------------------------------

if [ -f "${RUNNER_DIR}/config.sh" ]; then
    echo "[2/5] Runner already downloaded at ${RUNNER_DIR}"
else
    echo "[2/5] Downloading GitHub Actions runner..."
    mkdir -p "$RUNNER_DIR"
    cd "$RUNNER_DIR"

    # Determine architecture
    ARCH=$(uname -m)
    case "$ARCH" in
        x86_64)  RUNNER_ARCH="linux-x64" ;;
        aarch64) RUNNER_ARCH="linux-arm64" ;;
        *)       echo "Unsupported architecture: $ARCH"; exit 1 ;;
    esac

    # Get latest runner version
    RUNNER_VERSION=$(curl -sf https://api.github.com/repos/actions/runner/releases/latest \
        | grep -oP '"tag_name": "v\K[^"]+' || echo "2.319.1")
    echo "  Version: ${RUNNER_VERSION}"
    echo "  Arch:    ${RUNNER_ARCH}"

    TARBALL="actions-runner-${RUNNER_ARCH}-${RUNNER_VERSION}.tar.gz"
    curl -sL -o "${TARBALL}" \
        "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/${TARBALL}"
    tar xzf "${TARBALL}"
    rm -f "${TARBALL}"

    echo "  Downloaded to ${RUNNER_DIR}"
fi

cd "$RUNNER_DIR"
echo ""


# ---------------------------------------------------------------------------
# [3] Configure runner
# ---------------------------------------------------------------------------

echo "[3/5] Configuring runner..."
echo ""
echo "  You need a registration token from:"
echo "    ${REPO_URL}/settings/actions/runners/new"
echo ""
echo -n "  Enter registration token: "
read -r TOKEN

if [ -z "$TOKEN" ]; then
    echo "ERROR: Token is required"
    exit 1
fi

./config.sh \
    --url "$REPO_URL" \
    --token "$TOKEN" \
    --name "$RUNNER_NAME" \
    --labels "$RUNNER_LABELS" \
    --work "_work" \
    --replace \
    --unattended

echo ""


# ---------------------------------------------------------------------------
# [4] Install as systemd service
# ---------------------------------------------------------------------------

echo "[4/5] Installing as system service..."
sudo ./svc.sh install
sudo ./svc.sh start

echo ""
echo "  Service status:"
sudo ./svc.sh status || true
echo ""


# ---------------------------------------------------------------------------
# [5] Verify
# ---------------------------------------------------------------------------

echo "[5/5] Verifying runner..."

# Check the service is running
if sudo ./svc.sh status > /dev/null 2>&1; then
    echo "  [OK] Runner service is running"
else
    echo "  [WARN] Runner service may not be running — check manually"
fi

echo ""
echo "============================================================"
echo "  Self-Hosted Runner Setup Complete"
echo "============================================================"
echo ""
echo "  Runner name:  ${RUNNER_NAME}"
echo "  Labels:       ${RUNNER_LABELS}"
echo "  Service:      actions.runner.*.${RUNNER_NAME}.service"
echo "  Work dir:     ${RUNNER_DIR}/_work"
echo ""
echo "Verify at:"
echo "  ${REPO_URL}/settings/actions/runners"
echo ""
echo "Usage in workflows:"
echo "  runs-on: [self-hosted, orbital-sigint]"
echo ""
echo "Management:"
echo "  sudo ${RUNNER_DIR}/svc.sh status"
echo "  sudo ${RUNNER_DIR}/svc.sh stop"
echo "  sudo ${RUNNER_DIR}/svc.sh start"
echo "  journalctl -u actions.runner.*.${RUNNER_NAME}.service -f"
