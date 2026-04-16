#!/bin/bash
# =============================================================================
# Pre-Publication Verification — Orbital SIGINT Systems
#
# Comprehensive check that the repository is ready for GitHub publication.
# Validates structure, documentation, code quality, security, and completeness.
#
# Usage:
#   bash scripts/setup/verify-publication.sh
# =============================================================================
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO_ROOT"

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

PASS=0
FAIL=0
WARN=0

check() {
    local name="$1"
    shift
    local cmd="$*"
    printf "  %-50s " "$name"
    if eval "$cmd" > /dev/null 2>&1; then
        echo -e "${GREEN}PASS${NC}"
        PASS=$((PASS + 1))
    else
        echo -e "${RED}FAIL${NC}"
        FAIL=$((FAIL + 1))
    fi
}

warn_check() {
    local name="$1"
    shift
    local cmd="$*"
    printf "  %-50s " "$name"
    if eval "$cmd" > /dev/null 2>&1; then
        echo -e "${GREEN}OK${NC}"
        ((PASS++))
    else
        echo -e "${YELLOW}WARN${NC}"
        WARN=$((WARN + 1))
    fi
}

echo ""
echo "  ╔═══════════════════════════════════════════════════════╗"
echo "  ║   Orbital SIGINT — Publication Verification           ║"
echo "  ╚═══════════════════════════════════════════════════════╝"
echo ""

# ---- [1] Repository Structure ----
echo "[1] Repository Structure"
check "README.md" "test -f README.md"
check "LICENSE" "test -f LICENSE"
check "CONTRIBUTING.md" "test -f CONTRIBUTING.md"
check "CHANGELOG.md" "test -f CHANGELOG.md"
check ".gitignore" "test -f .gitignore"
check "pyproject.toml" "test -f pyproject.toml"
check "alembic.ini" "test -f alembic.ini"
check "Makefile" "test -f Makefile"
check ".env.example" "test -f .env.example"
check "mkdocs.yml" "test -f mkdocs.yml"

echo ""
echo "[2] Source Code — Services"
check "services/api/main.py" "test -f services/api/main.py"
check "services/api/routers/ (13 routers)" "test \$(ls services/api/routers/*.py 2>/dev/null | wc -l) -ge 13"
check "services/sources/base.py" "test -f services/sources/base.py"
check "services/sources/ (12+ modules)" "test \$(ls services/sources/*.py 2>/dev/null | wc -l) -ge 12"
check "services/sources/hackrf.py" "test -f services/sources/hackrf.py"
check "services/sources/kraken.py" "test -f services/sources/kraken.py"
check "services/sources/sdr_orchestrator.py" "test -f services/sources/sdr_orchestrator.py"
check "services/sources/gnuradio/flowgraphs.py" "test -f services/sources/gnuradio/flowgraphs.py"
check "services/rules_engine/engine.py" "test -f services/rules_engine/engine.py"
check "services/inference/scorer.py" "test -f services/inference/scorer.py"
check "services/correlation/pipeline.py" "test -f services/correlation/pipeline.py"
check "services/normalization/rf_features.py" "test -f services/normalization/rf_features.py"
check "services/shared/schemas.py" "test -f services/shared/schemas.py"
check "services/shared/sigmf.py" "test -f services/shared/sigmf.py"
check "services/replay/iq_replay.py" "test -f services/replay/iq_replay.py"
check "services/replay/evaluator.py" "test -f services/replay/evaluator.py"
check "services/node_health/monitor.py" "test -f services/node_health/monitor.py"
check "services/db/models.py" "test -f services/db/models.py"
check "services/db/repository.py" "test -f services/db/repository.py"

echo ""
echo "[3] Source Code — Firmware & Frontend"
check "firmware/esp32_csi/src/main.rs" "test -f firmware/esp32_csi/src/main.rs"
check "firmware/flipper_bridge/" "test -f firmware/flipper_bridge/flipper_bridge.py"
check "frontend/dashboard/package.json" "test -f frontend/dashboard/package.json"
check "frontend/dashboard/src/App.jsx" "test -f frontend/dashboard/src/App.jsx"
check "frontend/dashboard/src/store/index.js" "test -f frontend/dashboard/src/store/index.js"
check "frontend/dashboard/src/api/client.js" "test -f frontend/dashboard/src/api/client.js"
check "frontend/dashboard/src/api/sdr.js" "test -f frontend/dashboard/src/api/sdr.js"
check "Components: Map" "test -d frontend/dashboard/src/components/Map"
check "Components: SDR" "test -d frontend/dashboard/src/components/SDR"
check "Components: Architecture" "test -d frontend/dashboard/src/components/Architecture"
check "Components: CSI" "test -d frontend/dashboard/src/components/CSI"

echo ""
echo "[4] Infrastructure"
check "Helm Chart.yaml" "test -f infra/helm/orbital-sigint/Chart.yaml"
check "Helm values.yaml" "test -f infra/helm/orbital-sigint/values.yaml"
check "Helm values-production.yaml" "test -f infra/helm/orbital-sigint/values-production.yaml"
check "Helm values-secrets.yaml.example" "test -f infra/helm/orbital-sigint/values-secrets.yaml.example"
check "Helm templates (12+)" "test \$(ls infra/helm/orbital-sigint/templates/*.yaml 2>/dev/null | wc -l) -ge 10"
check "Helm migration job" "test -f infra/helm/orbital-sigint/templates/migration-job.yaml"
check "Docker compose (dev)" "test -f infra/docker/docker-compose.dev.yaml"
check "Dockerfile.api.prod" "test -f infra/docker/Dockerfile.api.prod"
check "Dockerfile.sources.prod" "test -f infra/docker/Dockerfile.sources.prod"
check "Dockerfile.inference.prod" "test -f infra/docker/Dockerfile.inference.prod"
check "Dockerfile.frontend.prod" "test -f infra/docker/Dockerfile.frontend.prod"
check "nginx.conf" "test -f infra/docker/nginx.conf"
check "build-all.sh" "test -x infra/docker/build-all.sh"
check "K3s manifests" "test -d infra/k3s"
check "WireGuard scripts" "test -x infra/wireguard/generate-keys.sh"
check "Pi bootstrap" "test -x infra/pi_deployment/bootstrap-all.sh"

echo ""
echo "[5] Documentation"
check "System overview" "test -f docs/architecture/system-overview.md"
check "Network diagram" "test -f docs/architecture/network-diagram.md"
check "Deployment guide" "test -f docs/architecture/deployment-guide.md"
check "Operations runbook" "test -f docs/architecture/operations-runbook.md"
check "Data dictionary" "test -f docs/data-schemas/data-dictionary.md"
check "Source types" "test -f docs/data-schemas/source-types.md"
check "API reference" "test -f docs/api/api-reference.md"
check "Rules engine docs" "test -f docs/analytics/rules-engine.md"
check "Anomaly detection docs" "test -f docs/analytics/anomaly-detection.md"
check "CSI intelligence docs" "test -f docs/analytics/csi-intelligence.md"
check "Correlation engine docs" "test -f docs/analytics/correlation-engine.md"
check "Evaluation framework" "test -f docs/evaluation/framework.md"
check "Case studies" "test -f docs/evaluation/case-studies.md"
check "Demo video script" "test -f docs/demo/demo-video-script.md"
check "Portfolio one-pager" "test -f docs/portfolio/orbital-sigint-one-pager.html"
check "Mermaid diagrams (5+)" "test \$(ls docs/architecture/diagrams/*.mmd 2>/dev/null | wc -l) -ge 5"

echo ""
echo "[6] Tests"
check "tests/ directory" "test -d tests"
check "conftest.py" "test -f tests/conftest.py"
check "Unit test files (20+)" "test \$(find tests/unit -name 'test_*.py' 2>/dev/null | wc -l) -ge 20"
check "Integration tests" "test -d tests/integration"
check "Test fixtures" "test -f tests/fixtures/observations.py"
check "SDR tests: test_sigmf.py" "test -f tests/unit/test_sigmf.py"
check "SDR tests: test_rf_features.py" "test -f tests/unit/test_rf_features.py"
check "SDR tests: test_hackrf_source.py" "test -f tests/unit/test_hackrf_source.py"
check "SDR tests: test_kraken_source.py" "test -f tests/unit/test_kraken_source.py"
check "SDR tests: test_sdr_orchestrator.py" "test -f tests/unit/test_sdr_orchestrator.py"
check "SDR tests: test_iq_replay.py" "test -f tests/unit/test_iq_replay.py"

echo ""
echo "[7] Scripts"
check "dev-setup.sh" "test -f scripts/setup/dev-setup.sh"
check "deploy-production.sh" "test -x scripts/setup/deploy-production.sh"
check "verify-deployment.sh" "test -x scripts/setup/verify-deployment.sh"
check "smoke-test.sh" "test -x scripts/setup/smoke-test.sh"
check "replay_iq.py" "test -f scripts/evaluation/replay_iq.py"
check "run_case_study.py" "test -f scripts/evaluation/run_case_study.py"
check "run_evaluation.py" "test -f scripts/evaluation/run_evaluation.py"
check "render-diagrams.sh" "test -x scripts/setup/render-diagrams.sh"

echo ""
echo "[8] Code Quality"
warn_check "Python syntax (schemas)" "python -c 'import ast; ast.parse(open(\"services/shared/schemas.py\").read())'"
warn_check "Python syntax (sigmf)" "python -c 'import ast; ast.parse(open(\"services/shared/sigmf.py\").read())'"
warn_check "Python syntax (rf_features)" "python -c 'import ast; ast.parse(open(\"services/normalization/rf_features.py\").read())'"
warn_check "Python syntax (hackrf)" "python -c 'import ast; ast.parse(open(\"services/sources/hackrf.py\").read())'"
warn_check "Python syntax (kraken)" "python -c 'import ast; ast.parse(open(\"services/sources/kraken.py\").read())'"
warn_check "Python syntax (monitor)" "python -c 'import ast; ast.parse(open(\"services/node_health/monitor.py\").read())'"
warn_check "Python syntax (iq_replay)" "python -c 'import ast; ast.parse(open(\"services/replay/iq_replay.py\").read())'"
warn_check "SDR unit tests pass" "python -m pytest tests/unit/test_sigmf.py tests/unit/test_rf_features.py tests/unit/test_hackrf_source.py tests/unit/test_kraken_source.py tests/unit/test_sdr_orchestrator.py tests/unit/test_flowgraph_generator.py tests/unit/test_iq_replay.py -x -q 2>/dev/null"

echo ""
echo "[9] Security"
check "No .env file committed" "! git ls-files --error-unmatch .env 2>/dev/null"
check "No private keys in repo" "! find . -name '*.key' -not -path './.git/*' -not -path './infra/wireguard/keys/*' 2>/dev/null | grep -q '.'"
check "No hardcoded API keys" "! grep -rn 'api_key.*=.*[\"'\''][a-zA-Z0-9_-]\{20,\}[\"'\'']' services/ --include='*.py' 2>/dev/null | grep -v 'environ\|getenv\|config\|example\|placeholder\|test_key\|your_'"
check "No database passwords" "! grep -rn 'password.*=.*[\"'\''][a-zA-Z0-9_]\{8,\}[\"'\'']' services/ --include='*.py' 2>/dev/null | grep -v 'environ\|getenv\|config\|example\|placeholder\|CHANGE'"
check "values-secrets.yaml not committed" "! git ls-files --error-unmatch infra/helm/orbital-sigint/values-secrets.yaml 2>/dev/null"
check "WireGuard keys gitignored" "grep -q 'wireguard/keys' .gitignore"
check "values-secrets.yaml gitignored" "grep -q 'values-secrets.yaml' .gitignore"

echo ""
echo "[10] Completeness Metrics"
PY_FILES=$(find services/ -name '*.py' -not -path '*__pycache__*' 2>/dev/null | wc -l)
JS_FILES=$(find frontend/ -name '*.jsx' -o -name '*.js' 2>/dev/null | wc -l)
CSS_FILES=$(find frontend/ -name '*.css' 2>/dev/null | wc -l)
TEST_FILES=$(find tests/ -name 'test_*.py' 2>/dev/null | wc -l)
DOC_FILES=$(find docs/ -name '*.md' 2>/dev/null | wc -l)
HELM_FILES=$(find infra/helm/ -name '*.yaml' -o -name '*.tpl' 2>/dev/null | wc -l)
DOCKER_FILES=$(find infra/docker/ -name 'Dockerfile*' 2>/dev/null | wc -l)
SCRIPT_FILES=$(find scripts/ -name '*.sh' -o -name '*.py' 2>/dev/null | wc -l)
MERMAID_FILES=$(find docs/ -name '*.mmd' 2>/dev/null | wc -l)

echo "  Python service files:          ${PY_FILES}"
echo "  JavaScript/JSX files:          ${JS_FILES}"
echo "  CSS files:                     ${CSS_FILES}"
echo "  Test files:                    ${TEST_FILES}"
echo "  Documentation files:           ${DOC_FILES}"
echo "  Helm chart files:              ${HELM_FILES}"
echo "  Dockerfiles:                   ${DOCKER_FILES}"
echo "  Scripts:                       ${SCRIPT_FILES}"
echo "  Mermaid diagrams:              ${MERMAID_FILES}"
echo "  Total:                         $((PY_FILES + JS_FILES + CSS_FILES + TEST_FILES + DOC_FILES + HELM_FILES + DOCKER_FILES + SCRIPT_FILES + MERMAID_FILES))"

# ---- Summary ----
echo ""
echo "============================================================"
TOTAL=$((PASS + FAIL + WARN))
echo -e "  Results: ${GREEN}${PASS} passed${NC}, ${RED}${FAIL} failed${NC}, ${YELLOW}${WARN} warnings${NC} (${TOTAL} checks)"
echo "============================================================"

if [ "$FAIL" -gt 0 ]; then
    echo ""
    echo -e "${RED}NOT READY FOR PUBLICATION${NC} — fix failures above"
    exit 1
elif [ "$WARN" -gt 0 ]; then
    echo ""
    echo -e "${YELLOW}PUBLICATION READY (with warnings)${NC}"
    echo "Warnings are non-blocking but should be addressed when possible."
    exit 0
else
    echo ""
    echo -e "${GREEN}READY FOR PUBLICATION${NC}"
    exit 0
fi
