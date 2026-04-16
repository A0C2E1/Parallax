#!/usr/bin/env bash
#
# dev-setup.sh — Set up the orbital-sigint development environment
#
# Prerequisites: Python 3.11+, Docker, Docker Compose
# Optional: Rust toolchain (for ingestion service development)
#
# Usage:
#   ./scripts/setup/dev-setup.sh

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

# -------------------------------------------------------------------
# Step 1: Check prerequisites
# -------------------------------------------------------------------
info "Checking prerequisites..."

MISSING=()

# Python 3.11+
if command -v python3 &>/dev/null; then
    PY_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
    PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
    PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)
    if [ "$PY_MAJOR" -lt 3 ] || ([ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 11 ]); then
        error "Python 3.11+ required (found $PY_VERSION)"
        MISSING+=("python3.11+")
    else
        info "Python $PY_VERSION found"
    fi
else
    error "python3 not found"
    MISSING+=("python3")
fi

# Docker
if command -v docker &>/dev/null; then
    info "Docker found: $(docker --version | head -1)"
else
    warn "Docker not found — needed for database services"
    MISSING+=("docker")
fi

# Docker Compose
if docker compose version &>/dev/null 2>&1; then
    info "Docker Compose found"
elif command -v docker-compose &>/dev/null; then
    info "docker-compose (standalone) found"
else
    warn "Docker Compose not found"
    MISSING+=("docker-compose")
fi

# Rust (optional)
if command -v rustc &>/dev/null; then
    info "Rust found: $(rustc --version)"
else
    warn "Rust not found — optional, only needed for ingestion service development"
fi

if [ ${#MISSING[@]} -gt 0 ]; then
    error "Missing required tools: ${MISSING[*]}"
    echo "Install them and re-run this script."
    exit 1
fi

# -------------------------------------------------------------------
# Step 2: Create Python virtual environment
# -------------------------------------------------------------------
if [ ! -d ".venv" ]; then
    info "Creating Python virtual environment..."
    python3 -m venv .venv
    info "Virtual environment created at .venv/"
else
    info "Virtual environment already exists"
fi

# Activate
# shellcheck disable=SC1091
source .venv/bin/activate

# -------------------------------------------------------------------
# Step 3: Install Python dependencies
# -------------------------------------------------------------------
info "Installing Python dependencies..."
pip install --upgrade pip --quiet
pip install -e ".[dev,sources,orbital]" --quiet
info "Dependencies installed"

# -------------------------------------------------------------------
# Step 4: Create .env if not exists
# -------------------------------------------------------------------
if [ ! -f ".env" ]; then
    info "Creating .env from .env.example..."
    cp .env.example .env
    # Override for local development (Docker services on localhost)
    sed -i 's|10\.0\.20\.3|localhost|g' .env
    info ".env created — edit it to add your API keys (ACLED, FIRMS, etc.)"
else
    info ".env already exists — skipping"
fi

# -------------------------------------------------------------------
# Step 5: Start Docker Compose dev services
# -------------------------------------------------------------------
info "Starting development services (PostgreSQL, Redis)..."
docker compose -f infra/docker/docker-compose.dev.yaml up -d postgres redis
info "Services starting..."

# -------------------------------------------------------------------
# Step 6: Wait for PostgreSQL to be healthy
# -------------------------------------------------------------------
info "Waiting for PostgreSQL to be ready..."
RETRIES=30
until docker compose -f infra/docker/docker-compose.dev.yaml exec -T postgres \
    pg_isready -U orbital -d orbital_sigint 2>/dev/null; do
    RETRIES=$((RETRIES - 1))
    if [ $RETRIES -le 0 ]; then
        error "PostgreSQL did not become ready in time"
        exit 1
    fi
    sleep 1
done
info "PostgreSQL is ready"

# -------------------------------------------------------------------
# Step 7: Create PostGIS extensions
# -------------------------------------------------------------------
info "Creating PostgreSQL extensions..."
docker compose -f infra/docker/docker-compose.dev.yaml exec -T postgres \
    psql -U orbital -d orbital_sigint -c "
        CREATE EXTENSION IF NOT EXISTS postgis;
        CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\";
        CREATE EXTENSION IF NOT EXISTS pg_trgm;
    " >/dev/null 2>&1
info "Extensions created (postgis, uuid-ossp, pg_trgm)"

# -------------------------------------------------------------------
# Step 8: Run Alembic migrations
# -------------------------------------------------------------------
info "Running database migrations..."
alembic upgrade head
info "Migrations complete"

# -------------------------------------------------------------------
# Step 9: Seed initial sensor node records
# -------------------------------------------------------------------
info "Seeding sensor node records..."
python scripts/setup/seed-nodes.py
info "Sensor nodes seeded"

# -------------------------------------------------------------------
# Step 10: Summary
# -------------------------------------------------------------------
echo ""
echo "=============================================="
info "Development environment ready"
echo "=============================================="
echo ""
echo "Services:"
echo "  PostgreSQL:  postgresql://orbital:orbital_sigint_2026@localhost:5432/orbital_sigint"
echo "  Redis:       redis://localhost:6379/0"
echo ""
echo "Useful commands:"
echo "  source .venv/bin/activate     # Activate virtual environment"
echo "  make test                     # Run test suite"
echo "  make lint                     # Run linters"
echo "  make fmt                      # Format code"
echo "  make migrate                  # Run pending migrations"
echo ""
echo "  # Start API server with hot reload:"
echo "  uvicorn services.api.main:app --host 0.0.0.0 --port 8768 --reload"
echo ""
echo "  # API docs:  http://localhost:8768/docs"
echo ""
echo "Next steps:"
echo "  1. Edit .env with your API keys (ACLED_API_KEY, FIRMS_MAP_KEY, etc.)"
echo "  2. Start the API: uvicorn services.api.main:app --reload"
echo "  3. Run tests: make test"
