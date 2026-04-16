#!/bin/bash
# =============================================================================
# Security Audit — Orbital SIGINT Systems
#
# Checks the codebase and deployment for common vulnerabilities:
#   1. Secrets in repository (API keys, passwords, private keys)
#   2. Authentication configuration
#   3. Input validation and sanitisation
#   4. Network security
#   5. Data protection (audit logging, TLS, integrity)
#   6. Dependency vulnerabilities
#   7. SQL injection protection
#   8. CORS and header security
#
# Exit codes:
#   0 — all critical checks pass (warnings are informational)
#   1 — one or more critical checks failed
#
# Usage:
#   bash scripts/setup/security-audit.sh
# =============================================================================
set -uo pipefail
# Note: set -e is intentionally omitted — the check/warn functions evaluate
# commands that may return non-zero, and arithmetic ((PASS++)) returns 1
# when the variable is 0.  We handle errors via the FAIL counter and the
# final exit code instead.

# Resolve repository root — works whether invoked via bash or sourced
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
else
    REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
fi
cd "$REPO_ROOT"

# ---------------------------------------------------------------------------
# Colour output (stripped if not a terminal)
# ---------------------------------------------------------------------------

if [ -t 1 ]; then
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    RED='\033[0;31m'
    NC='\033[0m'
else
    GREEN='' YELLOW='' RED='' NC=''
fi

PASS=0
FAIL=0
WARN=0

# check NAME COMMAND — critical (PASS/FAIL)
check() {
    local label="$1"; shift
    printf "  %-55s " "$label"
    if ( eval "$*" ) > /dev/null 2>&1; then
        echo -e "${GREEN}PASS${NC}"
        PASS=$((PASS + 1))
    else
        echo -e "${RED}FAIL${NC}"
        FAIL=$((FAIL + 1))
    fi
}

# warn NAME COMMAND — advisory (OK/WARN)
warn() {
    local label="$1"; shift
    printf "  %-55s " "$label"
    if ( eval "$*" ) > /dev/null 2>&1; then
        echo -e "${GREEN}OK${NC}"
        PASS=$((PASS + 1))
    else
        echo -e "${YELLOW}WARN${NC}"
        WARN=$((WARN + 1))
    fi
}

echo ""
echo "============================================================"
echo "  Orbital SIGINT — Security Audit"
echo "============================================================"
echo "  Repository: ${REPO_ROOT}"
echo ""


# ---------------------------------------------------------------------------
# [1] Secrets in Repository
# ---------------------------------------------------------------------------

echo "[1/8] Secrets in Repository"

check "No .env committed to git" \
    '! git ls-files --error-unmatch .env 2>/dev/null'

check "No private keys in working tree" \
    '! find . -name "*.key" -not -path "./.git/*" -not -path "*/node_modules/*" -not -path "*/.gitkeep" 2>/dev/null | grep -q "."'

check "No hardcoded API keys in source" \
    '! grep -rn "api_key\s*=\s*[\"'"'"']\w\{20,\}" services/ --include="*.py" 2>/dev/null | grep -v "environ\|config\|example\|test\|mock\|placeholder\|get("'

check "No hardcoded passwords in source" \
    '! grep -rn "password\s*=\s*[\"'"'"']\w\{8,\}" services/ --include="*.py" 2>/dev/null | grep -v "environ\|config\|example\|test\|mock\|placeholder\|get("'

check "No AWS/cloud credentials in source" \
    '! grep -rn "AKIA\|aws_secret_access_key" services/ --include="*.py" 2>/dev/null | grep -v "example\|test\|mock"'

check ".gitignore covers .env" \
    'grep -q "^\.env$" .gitignore'

check ".gitignore covers TLS keys" \
    'grep -q "security/certs/\*\.key" .gitignore'

check ".gitignore covers WireGuard keys" \
    'grep -q "wireguard/keys/\*\.key" .gitignore'

echo ""


# ---------------------------------------------------------------------------
# [2] Authentication
# ---------------------------------------------------------------------------

echo "[2/8] Authentication"

check "Auth module exists" \
    'test -f services/api/auth.py'

check "Role-based access control defined" \
    'grep -q "class Role" services/api/auth.py 2>/dev/null'

check "require_role dependency exists" \
    'grep -q "def require_role" services/api/auth.py 2>/dev/null'

check "API key hashing uses SHA-256" \
    'grep -q "sha256" services/api/auth.py 2>/dev/null'

check "Auth middleware in main.py" \
    'grep -q "inject_auth_state\|get_auth_manager" services/api/main.py 2>/dev/null'

warn "AUTH_REQUIRED documented in .env.example" \
    'grep -q "AUTH_REQUIRED" .env.example 2>/dev/null'

warn "API keys migration exists" \
    'test -f migrations/versions/005_api_keys.py'

echo ""


# ---------------------------------------------------------------------------
# [3] Input Validation
# ---------------------------------------------------------------------------

echo "[3/8] Input Validation"

check "Pydantic coordinate validation" \
    'grep -q "validate_lat\|Latitude.*-90.*90\|_validate_lat" services/shared/schemas.py 2>/dev/null'

check "JSONB sanitisation exists" \
    'grep -q "sanitize_jsonb" services/api/validation.py 2>/dev/null'

check "HTML tag stripping" \
    'grep -q "HTML\|<[^>]\|_HTML_TAG_RE" services/api/validation.py 2>/dev/null'

check "Path traversal prevention" \
    'grep -q "validate_path_ref\|path.traversal\|\.\.\|blocked" services/api/validation.py 2>/dev/null'

check "Request size middleware" \
    'grep -q "RequestSizeMiddleware" services/api/main.py 2>/dev/null'

check "JSON depth limit" \
    'grep -q "MAX_JSON_DEPTH\|depth" services/api/validation.py 2>/dev/null'

echo ""


# ---------------------------------------------------------------------------
# [4] Network Security
# ---------------------------------------------------------------------------

echo "[4/8] Network Security"

warn "WireGuard configuration exists" \
    'test -d infra/wireguard'

check "CORS not set to wildcard in code" \
    '! grep -q "ALLOWED_ORIGINS.*=.*\[.*\"\*\"" services/api/main.py 2>/dev/null'

check "CORS uses explicit origin list" \
    'grep -q "10\.0\.20\.\|localhost" services/api/main.py 2>/dev/null'

check "CORS exposes rate-limit headers" \
    'grep -q "X-RateLimit" services/api/main.py 2>/dev/null'

check "Rate limiting middleware present" \
    'grep -q "RateLimitMiddleware" services/api/main.py 2>/dev/null'

warn "Rate limiting enabled by default" \
    'grep -q "RATE_LIMITING_ENABLED.*true" .env.example 2>/dev/null'

echo ""


# ---------------------------------------------------------------------------
# [5] Data Protection
# ---------------------------------------------------------------------------

echo "[5/8] Data Protection"

check "Audit logging module exists" \
    'test -f services/api/audit.py'

check "Audit middleware in main.py" \
    'grep -q "AuditMiddleware" services/api/main.py 2>/dev/null'

check "Audit log migration exists" \
    'test -f migrations/versions/006_audit_log.py'

warn "TLS certificate generation script" \
    'test -f infra/security/generate-certs.sh'

warn "TLS certificate deployment script" \
    'test -f infra/security/deploy-certs.sh'

check "IPFS bundle integrity verification" \
    'grep -q "verify_bundle\|content_hash" services/archival/bundles.py 2>/dev/null'

check "SHA-256 content hashing" \
    'grep -q "sha256\|SHA-256" services/archival/bundles.py 2>/dev/null'

echo ""


# ---------------------------------------------------------------------------
# [6] Dependency Security
# ---------------------------------------------------------------------------

echo "[6/8] Dependency Security"

warn "pip audit (no known vulnerabilities)" \
    'command -v pip-audit > /dev/null 2>&1 && pip-audit --format json 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); sys.exit(1 if d.get(\"vulnerabilities\") else 0)" 2>/dev/null'

warn "npm audit (no high/critical)" \
    'test -d frontend/dashboard && cd frontend/dashboard && npm audit --json 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); v=d.get(\"vulnerabilities\",{}); sys.exit(1 if v.get(\"high\",0)+v.get(\"critical\",0)>0 else 0)" 2>/dev/null'

warn "Python packages pinned (requirements.txt or lock)" \
    'test -f requirements.txt || test -f poetry.lock || test -f pyproject.toml'

echo ""


# ---------------------------------------------------------------------------
# [7] SQL Injection Protection
# ---------------------------------------------------------------------------

echo "[7/8] SQL Injection Protection"

check "No f-string SQL in repository layer" \
    '! grep -rn "execute(f\"" services/db/repository.py 2>/dev/null'

check "No f-string SQL in routers" \
    '! grep -rn "execute(f\"" services/api/routers/ --include="*.py" 2>/dev/null | grep -v "migrations"'

check "Uses SQLAlchemy text() for raw SQL" \
    'grep -qE "import.*(text|sa_text)" services/db/repository.py 2>/dev/null'

check "Uses parameterised bind variables" \
    'grep -qE ":[a-z_]+" services/db/repository.py 2>/dev/null'

echo ""


# ---------------------------------------------------------------------------
# [8] Security Headers
# ---------------------------------------------------------------------------

echo "[8/8] Security Headers"

check "SecurityHeadersMiddleware present" \
    'grep -qF "SecurityHeadersMiddleware" services/api/main.py 2>/dev/null'

check "X-Content-Type-Options: nosniff" \
    'grep -qF "X-Content-Type-Options" services/api/main.py 2>/dev/null'

check "X-Frame-Options: DENY" \
    'grep -qF "X-Frame-Options" services/api/main.py 2>/dev/null'

check "Content-Security-Policy header" \
    'grep -qF "Content-Security-Policy" services/api/main.py 2>/dev/null'

check "XSS protection header" \
    'grep -qF "X-XSS-Protection" services/api/main.py 2>/dev/null'

check "Cache-Control for authenticated responses" \
    'grep -qF "Cache-Control" services/api/main.py 2>/dev/null'

check "Referrer-Policy header" \
    'grep -qF "Referrer-Policy" services/api/main.py 2>/dev/null'

echo ""


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

TOTAL=$((PASS + FAIL + WARN)) || true

echo "============================================================"
printf "  Results: ${GREEN}%d passed${NC}, ${RED}%d failed${NC}, ${YELLOW}%d warnings${NC}  (of %d checks)\n" \
    "$PASS" "$FAIL" "$WARN" "$TOTAL"
echo "============================================================"
echo ""

if [ "$FAIL" -gt 0 ]; then
    echo -e "${RED}CRITICAL: $FAIL security issue(s) found — address before deployment${NC}"
    exit 1
fi

if [ "$WARN" -gt 0 ]; then
    echo -e "${YELLOW}$WARN warning(s) — review to improve security posture${NC}"
else
    echo -e "${GREEN}All checks passed — no issues found${NC}"
fi
