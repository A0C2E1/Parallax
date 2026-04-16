#!/usr/bin/env bash
#
# dev-start.sh — Start the full Orbital SIGINT development environment.
#
# Starts PostgreSQL + Redis, runs migrations, seeds nodes, launches the
# FastAPI backend and Vite frontend dev server.
#
# Usage:
#   ./scripts/setup/dev-start.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }

cd "$PROJECT_ROOT"

echo ""
echo "  ╔══════════════════════════════════════════╗"
echo "  ║   ORBITAL SIGINT — Development Server    ║"
echo "  ╚══════════════════════════════════════════╝"
echo ""

# -------------------------------------------------------------------
# Prerequisites
# -------------------------------------------------------------------
MISSING=()
command -v docker &>/dev/null || MISSING+=("docker")
command -v node &>/dev/null   || MISSING+=("node")
command -v python3 &>/dev/null || MISSING+=("python3")

if [ ${#MISSING[@]} -gt 0 ]; then
    error "Missing: ${MISSING[*]}"
    exit 1
fi

# -------------------------------------------------------------------
# 1. Infrastructure
# -------------------------------------------------------------------
info "[1/5] Starting PostgreSQL + Redis..."
docker compose -f infra/docker/docker-compose.dev.yaml up -d postgres redis 2>/dev/null

# Wait for postgres
RETRIES=20
until docker compose -f infra/docker/docker-compose.dev.yaml exec -T postgres \
    pg_isready -U orbital -d orbital_sigint 2>/dev/null; do
    RETRIES=$((RETRIES - 1))
    if [ $RETRIES -le 0 ]; then
        error "PostgreSQL did not start in time"
        exit 1
    fi
    sleep 1
done

# Create extensions (idempotent)
docker compose -f infra/docker/docker-compose.dev.yaml exec -T postgres \
    psql -U orbital -d orbital_sigint -c "
        CREATE EXTENSION IF NOT EXISTS postgis;
        CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\";
        CREATE EXTENSION IF NOT EXISTS pg_trgm;
    " >/dev/null 2>&1
info "Infrastructure ready"

# -------------------------------------------------------------------
# 2. Migrations
# -------------------------------------------------------------------
info "[2/5] Running database migrations..."
# Activate venv if it exists
if [ -f .venv/bin/activate ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi
alembic upgrade head 2>/dev/null || warn "Migrations skipped (may need venv)"

# -------------------------------------------------------------------
# 3. Seed nodes
# -------------------------------------------------------------------
info "[3/5] Seeding sensor nodes..."
python3 scripts/setup/seed-nodes.py 2>/dev/null || warn "Seeding skipped"

# -------------------------------------------------------------------
# 4. FastAPI backend
# -------------------------------------------------------------------
info "[4/5] Starting FastAPI server on :8768..."
uvicorn services.api.main:app --host 0.0.0.0 --port 8768 --reload --log-level info &
API_PID=$!

# Wait for API to be ready
sleep 2
for i in $(seq 1 10); do
    if curl -sf http://localhost:8768/health >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

# -------------------------------------------------------------------
# 5. Frontend dev server
# -------------------------------------------------------------------
info "[5/5] Starting frontend on :3000..."
cd frontend/dashboard
npm install --silent 2>/dev/null
npm run dev &
FRONTEND_PID=$!
cd "$PROJECT_ROOT"

# -------------------------------------------------------------------
# Summary
# -------------------------------------------------------------------
echo ""
echo "  ╔══════════════════════════════════════════╗"
echo "  ║   All services running                   ║"
echo "  ╠══════════════════════════════════════════╣"
echo "  ║   Dashboard:  http://localhost:3000       ║"
echo "  ║   API:        http://localhost:8768       ║"
echo "  ║   API Docs:   http://localhost:8768/docs  ║"
echo "  ║   PostgreSQL: localhost:5432              ║"
echo "  ║   Redis:      localhost:6379              ║"
echo "  ╠══════════════════════════════════════════╣"
echo "  ║   Press Ctrl+C to stop all services      ║"
echo "  ╚══════════════════════════════════════════╝"
echo ""

# Graceful shutdown
cleanup() {
    echo ""
    info "Shutting down..."
    kill "$API_PID" "$FRONTEND_PID" 2>/dev/null || true
    docker compose -f infra/docker/docker-compose.dev.yaml stop 2>/dev/null || true
    info "Stopped"
}

trap cleanup EXIT INT TERM
wait
